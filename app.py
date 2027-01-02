import os
import sys
from pathlib import Path

# Use the project virtual environment when app.py is launched directly.
# This prevents the system Python 3.14 (or any interpreter without Flask)
# from starting the application with missing dependencies.
if __name__ == "__main__":
    project_root = Path(__file__).resolve().parent
    venv_python = (
        project_root / ".venv" / "Scripts" / "python.exe"
        if os.name == "nt"
        else project_root / ".venv" / "bin" / "python"
    )
    if venv_python.is_file() and Path(sys.executable).resolve() != venv_python.resolve():
        os.execv(str(venv_python), [str(venv_python), str(Path(__file__).resolve()), *sys.argv[1:]])

import base64
import binascii
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, send_from_directory, session
from datetime import datetime, timedelta
from functools import wraps
from werkzeug.security import check_password_hash, generate_password_hash
import io
import random
import re
import smtplib
from email.message import EmailMessage
import os
import shutil
import subprocess
import tempfile
import cv2
import numpy as np
import face_recognition
from scipy.io import wavfile
import json
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

try:
    import imageio_ffmpeg
except ImportError:
    imageio_ffmpeg = None

# Import Config
import config

# Load trained face encodings for recognition
from models.face import known_face_encodings, known_face_names, load_face_encodings
from models.train_face import train_faces
from models.voice_embeddings import (
    MODEL_REVISION,
    VoiceModelUnavailable,
    decode_voice_data_url,
    extract_voice_embedding,
)

# Import Database
from models.database import (
    db,
    Student,
    Attendance,
    AttendanceSheetSync,
    Admin,
    Teacher,
    init_database,
    student_roll_number_key,
)

from models.attendance import AttendanceManager
from integrations.google_sheets import (
    GoogleSheetsSyncError,
    enqueue_existing_attendance,
    sync_pending_attendance,
    start_attendance_sync_scheduler,
    upload_attendance_month,
)
from assistant.attendance_assistant import (
    answer_attendance_question,
    is_attendance_chart_question,
    is_all_grades_attendance_question,
    is_live_attendance_question,
    monthly_attendance_chart_data,
)
from assistant.system_assistant import (
    answer_system_question,
    is_teacher_count_question,
    is_teacher_list_question,
)

# ==========================================
# Create Flask App
# ==========================================
app = Flask(__name__)

# Keep template edits visible during local development without restarting Flask.
app.config["TEMPLATES_AUTO_RELOAD"] = True

# Registration submits several base64 voice samples in one form.
app.config["MAX_CONTENT_LENGTH"] = 32 * 1024 * 1024
MAX_ATTENDANCE_PHOTOS = 20
MAX_ATTENDANCE_PHOTO_BYTES = 10 * 1024 * 1024


@app.after_request
def add_media_security_headers(response):
    response.headers["Permissions-Policy"] = "camera=(self), microphone=(self)"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.errorhandler(413)
def request_entity_too_large(error):
    return jsonify({"success": False, "message": "Request entity too large. Reduce upload size or increase MAX_CONTENT_LENGTH."}), 413


@app.route("/healthz")
def healthz():
    return jsonify({"status": "ok"})


@app.route("/readyz")
def readyz():
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify({"status": "ready"})
    except Exception:
        return jsonify({"status": "not ready"}), 503

# ==========================================
# Configuration
# ==========================================
app.config["SECRET_KEY"] = config.SECRET_KEY
app.config["SQLALCHEMY_DATABASE_URI"] = config.SQLALCHEMY_DATABASE_URI
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = config.SQLALCHEMY_TRACK_MODIFICATIONS

# Initialize Database
init_database(app)

if (
    config.GOOGLE_SHEETS_CREDENTIALS_FILE
    and config.GOOGLE_SHEETS_SPREADSHEET_ID
):
    with app.app_context():
        try:
            enqueue_existing_attendance()
        except GoogleSheetsSyncError as error:
            app.logger.error("Google Sheets attendance sync is pending: %s", error)

otp_store = {}


def reload_known_faces():
    global known_face_encodings, known_face_names
    known_face_encodings, known_face_names = load_face_encodings()


def ffmpeg_decode_audio(raw_bytes, target_sr=16000):
    try:
        ffmpeg_executable = (
            imageio_ffmpeg.get_ffmpeg_exe()
            if imageio_ffmpeg
            else "ffmpeg"
        )
        result = subprocess.run(
            [
                ffmpeg_executable,
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                "pipe:0",
                "-ac",
                "1",
                "-ar",
                str(target_sr),
                "-f",
                "s16le",
                "pipe:1"
            ],
            input=raw_bytes,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True
        )
        audio = np.frombuffer(result.stdout, dtype="<i2").copy()
        return target_sr, audio
    except Exception as error:
        print(f"Audio decode failed. Install ffmpeg or imageio-ffmpeg: {error}")
        return None, None


def load_audio_bytes(raw_bytes, target_sr=16000):
    if (
        len(raw_bytes) >= 12
        and raw_bytes[:4] in (b"RIFF", b"RIFX", b"RF64")
        and raw_bytes[8:12] == b"WAVE"
    ):
        try:
            with io.BytesIO(raw_bytes) as stream:
                return wavfile.read(stream)
        except (OSError, ValueError, EOFError):
            pass
    return ffmpeg_decode_audio(raw_bytes, target_sr=target_sr)


def normalize_audio(audio):
    if audio.dtype == np.int16:
        audio = audio.astype(np.float32) / 32768.0
    elif audio.dtype == np.int32:
        audio = audio.astype(np.float32) / 2147483648.0
    elif audio.dtype == np.uint8:
        audio = (audio.astype(np.float32) - 128) / 128.0
    else:
        audio = audio.astype(np.float32)

    if audio.ndim > 1:
        audio = np.mean(audio, axis=1)

    if np.max(np.abs(audio)) > 0:
        audio = audio / np.max(np.abs(audio))

    return audio


def resample_audio(audio, orig_sr, target_sr):
    if orig_sr == target_sr:
        return audio
    duration = len(audio) / orig_sr
    target_length = int(round(duration * target_sr))
    if target_length <= 0:
        return np.array([], dtype=np.float32)
    return np.interp(
        np.linspace(0, len(audio) - 1, target_length),
        np.arange(len(audio)),
        audio
    )


def generate_otp(length=6):
    return str(random.randint(10 ** (length - 1), (10 ** length) - 1)).zfill(length)


def send_otp_email(email_address, otp):
    if not config.SMTP_SERVER:
        print(f"OTP for {email_address}: {otp}")
        return True

    try:
        msg = EmailMessage()
        msg["Subject"] = "Your OTP Code"
        msg["From"] = config.OTP_EMAIL_FROM
        msg["To"] = email_address
        msg.set_content(
            f"Your OTP code is {otp}. It will expire in {config.OTP_TTL_MINUTES} minutes."
        )

        with smtplib.SMTP(config.SMTP_SERVER, config.SMTP_PORT) as server:
            if config.SMTP_USE_TLS:
                server.starttls()
            if config.SMTP_USERNAME and config.SMTP_PASSWORD:
                server.login(config.SMTP_USERNAME, config.SMTP_PASSWORD)
            server.send_message(msg)
        return True
    except Exception as exc:
        print("OTP email failed:", exc)
        return False


def save_otp(email_address, otp):
    otp_store[email_address.lower()] = {
        "code": otp,
        "expires_at": datetime.utcnow() + timedelta(minutes=config.OTP_TTL_MINUTES)
    }


def verify_otp(email_address, otp):
    key = email_address.lower()
    entry = otp_store.get(key)
    if not entry:
        return False
    if datetime.utcnow() > entry["expires_at"]:
        otp_store.pop(key, None)
        return False
    if str(otp) != str(entry["code"]):
        return False
    otp_store.pop(key, None)
    return True


def _voice_sample_paths():
    supported_extensions = {".wav", ".webm", ".ogg", ".mp4"}
    try:
        filenames = sorted(os.listdir(config.VOICE_DATASET))
    except FileNotFoundError:
        return []
    return [
        os.path.join(config.VOICE_DATASET, filename)
        for filename in filenames
        if os.path.splitext(filename)[1].lower() in supported_extensions
        and os.path.isfile(os.path.join(config.VOICE_DATASET, filename))
    ]


def _voice_roll_number(filename):
    base_name = os.path.splitext(os.path.basename(filename))[0]
    prefix, separator, suffix = base_name.rpartition("_")
    return prefix if separator and suffix.isdigit() else base_name


def _voice_dataset_signature(voice_paths):
    signature = []
    for voice_path in voice_paths:
        stat = os.stat(voice_path)
        signature.append((os.path.basename(voice_path), stat.st_size, stat.st_mtime_ns))
    return json.dumps(
        {"model": MODEL_REVISION, "samples": signature},
        separators=(",", ":"),
    )


_cached_voice_profile_signature = None
_cached_voice_profiles = None


def build_voice_profiles(force=False):
    global _cached_voice_profile_signature, _cached_voice_profiles
    voice_paths = _voice_sample_paths()
    signature = _voice_dataset_signature(voice_paths)
    cache_path = os.path.join(
        config.VOICE_MODEL_CACHE_DIR,
        "voice_profiles.npz",
    )

    if (
        not force
        and signature == _cached_voice_profile_signature
        and _cached_voice_profiles is not None
    ):
        return _cached_voice_profiles

    if not force and os.path.isfile(cache_path):
        try:
            with np.load(cache_path, allow_pickle=False) as cached:
                if str(cached["signature"].item()) == signature:
                    rolls = cached["rolls"].tolist()
                    embeddings = cached["embeddings"]
                    profiles = list(zip(rolls, embeddings))
                    _cached_voice_profile_signature = signature
                    _cached_voice_profiles = profiles
                    return profiles
        except (OSError, ValueError, KeyError) as error:
            app.logger.warning("Unable to load cached voice profiles: %s", error)

    profiles = []
    for voice_path in voice_paths:
        try:
            with open(voice_path, "rb") as voice_file:
                sample_rate, audio = load_audio_bytes(voice_file.read())
            if sample_rate is None or audio is None:
                continue
            audio = resample_audio(
                normalize_audio(audio),
                sample_rate,
                config.SAMPLE_RATE,
            )
            embedding = extract_voice_embedding(
                audio,
                config.SAMPLE_RATE,
                config.VOICE_MODEL_CACHE_DIR,
            )
            if embedding is not None:
                profiles.append((_voice_roll_number(voice_path), embedding))
        except (OSError, ValueError, TypeError) as error:
            app.logger.warning(
                "Unable to process voice sample %s: %s",
                os.path.basename(voice_path),
                error,
            )

    os.makedirs(config.VOICE_MODEL_CACHE_DIR, exist_ok=True)
    file_descriptor, temporary_path = tempfile.mkstemp(
        dir=config.VOICE_MODEL_CACHE_DIR,
        prefix=".voice-profiles-",
        suffix=".npz",
    )
    try:
        with os.fdopen(file_descriptor, "wb") as profile_file:
            np.savez_compressed(
                profile_file,
                signature=np.asarray(signature),
                rolls=np.asarray([roll for roll, _ in profiles], dtype=np.str_),
                embeddings=(
                    np.stack([embedding for _, embedding in profiles])
                    if profiles
                    else np.empty((0, 256), dtype=np.float32)
                ),
            )
        os.replace(temporary_path, cache_path)
    finally:
        if os.path.exists(temporary_path):
            os.remove(temporary_path)

    _cached_voice_profile_signature = signature
    _cached_voice_profiles = profiles
    return profiles


def voice_match_scores(query_features, eligible_rolls=None):
    eligible_rolls = set(eligible_rolls) if eligible_rolls is not None else None
    student_features = {}
    for roll_number, embedding in build_voice_profiles():
        if eligible_rolls is not None and roll_number not in eligible_rolls:
            continue
        student_features.setdefault(roll_number, []).append(embedding)
    scores = [
        (
            roll_number,
            max(float(np.dot(query_features, sample)) for sample in samples),
        )
        for roll_number, samples in student_features.items()
    ]
    return sorted(scores, key=lambda match: match[1], reverse=True)


def voice_embedding_from_bytes(voice_bytes):
    sample_rate, audio = load_audio_bytes(voice_bytes)
    if sample_rate is None or audio is None:
        return None
    audio = resample_audio(normalize_audio(audio), sample_rate, config.SAMPLE_RATE)
    return extract_voice_embedding(
        audio,
        config.SAMPLE_RATE,
        config.VOICE_MODEL_CACHE_DIR,
    )


def match_voice(voice_bytes, eligible_rolls=None, threshold=None):
    query_features = voice_embedding_from_bytes(voice_bytes)
    if query_features is None:
        return None, None

    matches = voice_match_scores(query_features, eligible_rolls)
    if not matches:
        return None, None

    best_roll, best_score = matches[0]
    if threshold is None:
        threshold = config.VOICE_MATCH_THRESHOLD
    if best_score <= threshold:
        return None, None

    return best_roll, best_score

# ==========================================
# Home Page
# ==========================================
TEACHER_GRADES = [
    "LKG", "UKG", "1st", "2nd", "3rd", "4th", "5th", "6th",
    "7th", "8th", "9th", "10th", "11th", "12th"
]


def _requested_grade(question):
    match = re.search(
        r"\b(?:grade|class)\s+(?P<grade>LKG|UKG|\d{1,2}(?:st|nd|rd|th)?)\b",
        question,
        re.IGNORECASE,
    )
    if not match:
        return None, False

    requested = match.group("grade").casefold()
    for grade in TEACHER_GRADES:
        if requested == grade.casefold() or (
            requested.isdigit() and grade[:-2] == requested
        ):
            return grade, True
    return None, True


@app.route("/")
def start_attendance():
    return redirect(url_for("attendance_page", public=1, grade="11th"))


@app.route("/home")
def home():
    return render_template("index.html")


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if (
            not session.get("admin_logged_in")
            or session.get("admin_username") != "admin"
        ):
            session.pop("admin_logged_in", None)
            session.pop("admin_username", None)
            flash("Please log in as admin to access this page.", "warning")
            return redirect(url_for("login", next=request.path))
        if not session.get("teacher_grade") and request.endpoint != "teacher_grade":
            return redirect(url_for("teacher_grade", next=request.path))
        return f(*args, **kwargs)

    return decorated_function


def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        is_admin = (
            session.get("admin_logged_in")
            and session.get("admin_username") == "admin"
        )
        if not is_admin and not session.get("teacher_logged_in"):
            session.pop("admin_logged_in", None)
            session.pop("admin_username", None)
            flash("Please log in to access this page.", "warning")
            return redirect(url_for("login", next=request.path))
        return f(*args, **kwargs)

    return decorated_function


def grade_access_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        is_guest_attendance = (
            session.get("guest_attendance") is True
            and session.get("teacher_grade") in TEACHER_GRADES
        )
        public_grade = request.args.get("grade") or request.form.get("grade")
        if (
            not session.get("teacher_logged_in")
            and not (
                session.get("admin_logged_in")
                and session.get("admin_username") == "admin"
            )
            and request.args.get("public") == "1"
            and public_grade in TEACHER_GRADES
        ):
            session["teacher_grade"] = public_grade
            session["guest_attendance"] = True
            return f(*args, **kwargs)

        if (
            not session.get("teacher_logged_in")
            and not (
                session.get("admin_logged_in")
                and session.get("admin_username") == "admin"
            )
            and not is_guest_attendance
        ):
            session.pop("admin_logged_in", None)
            session.pop("admin_username", None)
            session.pop("guest_attendance", None)
            if request.endpoint == "attendance_page":
                return redirect(url_for("home"))
            flash("Please log in to access this page.", "warning")
            return redirect(url_for("login", next=request.path))

        if session.get("teacher_logged_in"):
            teacher = db.session.get(Teacher, session.get("teacher_id"))
            if not teacher:
                session.clear()
                flash("Your teacher account is unavailable. Please log in again.", "danger")
                return redirect(url_for("teacher_login"))
            if session.get("teacher_grade") not in (teacher.assigned_grades or []):
                session.pop("teacher_grade", None)
                return redirect(url_for("teacher_grade", next=request.path))

        if not session.get("teacher_grade"):
            return redirect(url_for("teacher_grade", next=request.path))
        return f(*args, **kwargs)

    return decorated_function


# ==========================================
# Admin Login
# ==========================================
@app.route("/login", methods=["GET", "POST"])
def login():
    return handle_login("Admin")


@app.route("/teacher-login", methods=["GET", "POST"])
def teacher_login():
    return handle_login("Teacher")


def handle_login(login_role):
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()

        if login_role == "Admin":
            account = Admin.query.filter_by(username="admin").first() if username == "admin" else None
            if account:
                stored_password = account.password or ""
                password_matches = (
                    stored_password == password or check_password_hash(stored_password, password)
                )
            else:
                password_matches = False

            if password_matches:
                session.clear()
                session["admin_logged_in"] = True
                session["admin_username"] = account.username
        else:
            account = (
                Teacher.query.filter_by(username=username).first()
                if username.casefold() != "admin"
                else None
            )
            password_matches = bool(
                account and check_password_hash(account.password or "", password)
            )

            if password_matches and account:
                if not account.assigned_grades:
                    flash("No grades are assigned to your account. Please contact the administrator.", "warning")
                    return render_template("login.html", login_role=login_role)

                session.clear()
                session["teacher_logged_in"] = True
                session["teacher_id"] = account.id
                session["teacher_username"] = account.username

        if password_matches:
            session.pop("teacher_grade", None)
            flash("Login successful.", "success")
            return redirect(url_for("teacher_grade", next=request.args.get("next")))

        flash("Invalid username or password.", "danger")

    return render_template("login.html", login_role=login_role)


@app.route("/teacher-grade", methods=["GET", "POST"])
@login_required
def teacher_grade():
    next_url = request.args.get("next") or request.form.get("next")
    is_admin = bool(
        session.get("admin_logged_in")
        and session.get("admin_username") == "admin"
    )
    if is_admin:
        available_grades = TEACHER_GRADES
    else:
        teacher = db.session.get(Teacher, session.get("teacher_id"))
        if not teacher:
            session.clear()
            flash("Your teacher account is unavailable. Please log in again.", "danger")
            return redirect(url_for("teacher_login"))
        available_grades = teacher.assigned_grades or []

    if request.method == "POST":
        selected_grade = request.form.get("grade", "").strip()
        if selected_grade not in available_grades:
            flash("Please select a valid grade.", "danger")
            return render_template(
                "teacher_grade.html",
                grades=available_grades,
                next_url=next_url,
                is_admin=is_admin
            )

        session["teacher_grade"] = selected_grade
        return redirect(next_url or url_for("dashboard"))

    return render_template(
        "teacher_grade.html",
        grades=available_grades,
        next_url=next_url,
        is_admin=is_admin
    )


@app.route("/admin/teachers", methods=["GET", "POST"])
@admin_required
def admin_teachers():
    if request.method == "POST":
        action = request.form.get("action", "add_teacher")
        if action == "delete_teacher":
            teacher_id = request.form.get("teacher_id", type=int)
            teacher = db.session.get(Teacher, teacher_id) if teacher_id else None
            if not teacher:
                flash("Teacher account not found.", "danger")
                return redirect(url_for("admin_teachers"))

            username = teacher.username
            db.session.delete(teacher)
            db.session.commit()
            flash(f"Teacher account {username} deleted.", "success")
            return redirect(url_for("admin_teachers"))

        selected_grades = request.form.getlist("grades")
        if any(grade not in TEACHER_GRADES for grade in selected_grades):
            flash("One or more selected grades are invalid.", "danger")
            return redirect(url_for("admin_teachers"))

        assigned_grades = [
            grade for grade in TEACHER_GRADES if grade in selected_grades
        ]

        if action == "assign_grades":
            teacher_id = request.form.get("teacher_id", type=int)
            teacher = db.session.get(Teacher, teacher_id) if teacher_id else None
            if not teacher:
                flash("Teacher account not found.", "danger")
                return redirect(url_for("admin_teachers"))

            teacher.assigned_grades = assigned_grades
            db.session.commit()
            flash(f"Grade assignments saved for {teacher.username}.", "success")
            return redirect(url_for("admin_teachers"))

        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        if not username or not password:
            flash("Teacher username and password are required.", "danger")
            return redirect(url_for("admin_teachers"))
        if len(username) > 100:
            flash("Teacher username must be 100 characters or fewer.", "danger")
            return redirect(url_for("admin_teachers"))
        normalized_username = username.casefold()
        username_in_use = (
            normalized_username == "admin"
            or db.session.query(Teacher.id).filter(
                db.func.lower(Teacher.username) == normalized_username
            ).first() is not None
            or db.session.query(Admin.id).filter(
                db.func.lower(Admin.username) == normalized_username
            ).first() is not None
        )
        if username_in_use:
            flash("That username is already in use.", "danger")
            return redirect(url_for("admin_teachers"))

        teacher = Teacher(
            username=username,
            password=generate_password_hash(password),
            assigned_grades=assigned_grades
        )
        db.session.add(teacher)
        db.session.commit()
        flash(f"Teacher account {username} created.", "success")
        return redirect(url_for("admin_teachers"))

    teachers = Teacher.query.order_by(Teacher.username).all()
    return render_template(
        "manage_teachers.html",
        teachers=teachers,
        grades=TEACHER_GRADES
    )


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


@app.route("/api/otp/send", methods=["POST"])
def send_otp_api():
    data = request.get_json(silent=True) or {}
    api_key = data.get("api_key", "")
    email_address = (data.get("email") or "").strip()

    if api_key != config.OTP_API_KEY:
        return jsonify({"success": False, "message": "Invalid OTP API key."}), 401

    if not email_address:
        return jsonify({"success": False, "message": "Email is required."}), 400

    otp = generate_otp()
    save_otp(email_address, otp)

    sent = send_otp_email(email_address, otp)
    if not sent:
        return jsonify({"success": False, "message": "Unable to send OTP email."}), 500

    return jsonify({
        "success": True,
        "message": "OTP sent successfully.",
        "expires_in_minutes": config.OTP_TTL_MINUTES
    })


@app.route("/api/otp/verify", methods=["POST"])
def verify_otp_api():
    data = request.get_json(silent=True) or {}
    api_key = data.get("api_key", "")
    email_address = (data.get("email") or "").strip()
    otp = (data.get("otp") or "").strip()

    if api_key != config.OTP_API_KEY:
        return jsonify({"success": False, "message": "Invalid OTP API key."}), 401

    if not email_address or not otp:
        return jsonify({"success": False, "message": "Email and OTP are required."}), 400

    if verify_otp(email_address, otp):
        return jsonify({"success": True, "message": "OTP verified successfully."})

    return jsonify({"success": False, "message": "Invalid or expired OTP."}), 400

# ==========================================
# Dashboard
# ==========================================
@app.route("/dashboard")
@grade_access_required
def dashboard():
    teacher_grade = session["teacher_grade"]
    students = sorted(
        Student.query.filter_by(year=teacher_grade).all(),
        key=student_roll_number_key,
    )
    student_ids = [student.id for student in students]

    total_students = len(students)

    total_attendance = Attendance.query.filter(
        Attendance.student_id.in_(student_ids)
    ).count() if student_ids else 0

    today = datetime.today().date()

    today_attendance = Attendance.query.filter(
        Attendance.date == today,
        Attendance.student_id.in_(student_ids)
    ).count() if student_ids else 0

    attendance = Attendance.query.filter(
        Attendance.student_id.in_(student_ids)
    ).order_by(Attendance.created_at.desc()).all() if student_ids else []

    return render_template(
        "dashboard.html",
        total_students=total_students,
        total_attendance=total_attendance,
        today_attendance=today_attendance,
        students=students,
        attendance=attendance,
        teacher_grade=teacher_grade,
        google_sheet_url=(
            "https://docs.google.com/spreadsheets/d/"
            f"{config.GOOGLE_SHEETS_SPREADSHEET_ID}/edit"
            f"#gid={config.GOOGLE_SHEETS_GID}"
            if config.GOOGLE_SHEETS_SPREADSHEET_ID
            else None
        ),
    )


@app.route("/api/attendance-assistant", methods=["POST"])
@admin_required
def attendance_assistant_api():
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"success": False, "message": "Please send a JSON object with a question."}), 400
    question = data.get("question")
    if not isinstance(question, str):
        question = ""
    question = question.strip()
    if not question:
        return jsonify({"success": False, "message": "Please enter a question."}), 400
    if len(question) > 300:
        return jsonify({"success": False, "message": "Please keep your question under 300 characters."}), 400
    try:
        grade = (
            None
            if is_all_grades_attendance_question(question)
            else session.get("teacher_grade")
        )
        message = answer_attendance_question(question, grade)
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    return jsonify({"success": True, "message": message})


@app.route("/api/system-assistant", methods=["POST"])
def system_assistant_api():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "message": "Please send a JSON object with a question."}), 400

    question = data.get("question")
    if not isinstance(question, str):
        question = ""
    question = question.strip()
    if not question:
        return jsonify({"success": False, "message": "Please enter a question."}), 400
    if len(question) > 300:
        return jsonify({"success": False, "message": "Please keep your question under 300 characters."}), 400

    teacher_count_question = is_teacher_count_question(question)
    if teacher_count_question or is_teacher_list_question(question):
        is_admin = (
            session.get("admin_logged_in")
            and session.get("admin_username") == "admin"
        )
        if not is_admin:
            return jsonify({
                "success": True,
                "message": "Teacher account information is available to administrators only. Please sign in as an admin to view it.",
            })

        if teacher_count_question:
            teacher_count = Teacher.query.count()
            if teacher_count == 1:
                message = "There is 1 teacher account."
            else:
                message = f"There are {teacher_count} teacher accounts."
        else:
            teachers = Teacher.query.order_by(Teacher.username).all()
            if not teachers:
                message = "There are no teacher accounts configured."
            else:
                teacher_details = [
                    f"{teacher.username} (Grades: "
                    f"{', '.join(teacher.assigned_grades or []) or 'none assigned'})"
                    for teacher in teachers
                ]
                message = "Teacher accounts:\n" + "\n".join(teacher_details)
        return jsonify({"success": True, "message": message})

    if is_live_attendance_question(question):
        is_admin = (
            session.get("admin_logged_in")
            and session.get("admin_username") == "admin"
        )
        teacher = (
            db.session.get(Teacher, session.get("teacher_id"))
            if session.get("teacher_logged_in")
            else None
        )
        requested_grade, grade_was_requested = _requested_grade(question)
        if grade_was_requested and requested_grade is None:
            return jsonify({
                "success": False,
                "message": "Please specify a valid grade from LKG, UKG, or 1st through 12th.",
            }), 400
        all_grades_requested = is_all_grades_attendance_question(question)
        if all_grades_requested and not is_admin:
            return jsonify({
                "success": True,
                "message": "Attendance information across all grades is available to administrators only. Please ask about a grade assigned to your account.",
            })

        grade = (
            None
            if all_grades_requested
            else requested_grade or session.get("teacher_grade")
        )
        has_grade_access = is_admin if all_grades_requested else (
            grade in TEACHER_GRADES
            and (
                is_admin
                or (teacher and grade in (teacher.assigned_grades or []))
            )
        )
        if has_grade_access:
            if is_attendance_chart_question(question):
                chart_data = monthly_attendance_chart_data(grade)
                grade_scope = f"grade {grade}" if grade else "all grades"
                message = (
                    f"Present, leave, and absent counts for each student in {grade_scope} "
                    f"for {chart_data['period']}. Absences count completed "
                    "weekdays with no Present or Leave mark, matching the monthly "
                    "Google Sheets report."
                )
                if not chart_data["students"]:
                    message = f"There are no students registered in {grade_scope}."
                return jsonify({
                    "success": True,
                    "message": message,
                    "attendance_chart": chart_data,
                })
            try:
                message = answer_attendance_question(question, grade)
            except ValueError as error:
                return jsonify({"success": False, "message": str(error)}), 400
            return jsonify({"success": True, "message": message})
        return jsonify({
            "success": True,
            "message": "Student-specific attendance information is protected. Sign in as an admin or teacher and select an authorized grade to ask about live records.",
        })

    return jsonify({"success": True, "message": answer_system_question(question)})


# ==========================================
# Register Student (Admin Only)
# ==========================================
@app.route("/register", methods=["GET", "POST"])
@admin_required
def register():
    # NOTE: Admin authentication removed for registration to allow student
    # registration without signing in. If you want to restrict this, re-add
    # the admin session check and enable the login flow.

    if request.method == "POST":

        name = request.form.get("name")
        roll = request.form.get("roll")
        department = request.form.get("department")
        year = request.form.get("year", "").strip()
        if year not in TEACHER_GRADES:
            flash("Please select a valid grade.", "danger")
            return redirect(url_for("register"))
        phone = request.form.get("phone")
        email = request.form.get("email")

        image_data = request.form.get("image")
        voice_data = request.form.get("voice")

        print("=" * 50)
        print("Image received:", image_data is not None)
        print("Voice received:", voice_data is not None)

        if image_data:
            print(image_data[:50])

        if voice_data:
            print(voice_data[:50])

        print("=" * 50)

        existing = Student.query.filter_by(
            roll_number=roll
        ).first()

        if existing:
            flash("Student already exists!", "danger")
            return redirect(url_for("register"))

        # Create folders
        face_folder = os.path.join(config.FACE_DATASET, roll)
        os.makedirs(face_folder, exist_ok=True)

        voice_folder = config.VOICE_DATASET
        os.makedirs(voice_folder, exist_ok=True)

        face_file = os.path.join(face_folder, "face.jpg")
        voice_file = None

        # Save face
        if image_data:
            try:
                header, encoded = image_data.split(",", 1)
                with open(face_file, "wb") as f:
                    f.write(base64.b64decode(encoded))
                print("Face Saved")
            except Exception as e:
                print("Face Save Error:", e)

        # Save voice(s)
        saved_voice_file = None
        voices_json = request.form.get("voices")
        if voices_json:
            try:
                samples = json.loads(voices_json)
                idx = 1
                for s in samples:
                    try:
                        header, encoded = s.split(",", 1)
                        mime = header.split(";", 1)[0].split(":", 1)[1]
                        extension = {
                            "audio/wav": "wav",
                            "audio/webm": "webm",
                            "audio/ogg": "ogg"
                        }.get(mime, "webm")
                        voice_file_path = os.path.join(voice_folder, f"{roll}_{idx}.{extension}")
                        with open(voice_file_path, "wb") as f:
                            f.write(base64.b64decode(encoded))
                        if idx == 1:
                            saved_voice_file = os.path.basename(voice_file_path)
                        idx += 1
                    except Exception:
                        continue
                print("Voice samples saved")
            except Exception as e:
                print("Voice Save Error:", e)
        elif voice_data:
            try:
                header, encoded = voice_data.split(",", 1)
                mime = header.split(";", 1)[0].split(":", 1)[1]
                extension = {
                    "audio/wav": "wav",
                    "audio/webm": "webm",
                    "audio/ogg": "ogg"
                }.get(mime, "webm")
                voice_file = os.path.join(voice_folder, f"{roll}.{extension}")
                with open(voice_file, "wb") as f:
                    f.write(base64.b64decode(encoded))
                saved_voice_file = os.path.basename(voice_file)
                print("Voice Saved")
            except Exception as e:
                print("Voice Save Error:", e)

        student = Student(
            name=name,
            roll_number=roll,
            department=department,
            year=year,
            phone=phone,
            email=email,
            face_folder=face_folder,
            voice_file=saved_voice_file
        )

        db.session.add(student)
        db.session.commit()
        session["teacher_grade"] = year

        try:
            train_faces()
            reload_known_faces()
        except Exception as e:
            print("Face retraining failed after registration:", e)
            flash("Student registered, but face model retraining failed. You may need to retrain manually.", "warning")
        else:
            flash("Student Registered Successfully! Face model updated.", "success")

        return redirect(url_for("dashboard"))

    return render_template("register.html", grades=TEACHER_GRADES)


@app.route("/students/<int:student_id>/edit", methods=["GET", "POST"])
@admin_required
def edit_student(student_id):
    student = Student.query.filter_by(
        id=student_id,
        year=session["teacher_grade"]
    ).first_or_404()

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        department = request.form.get("department", "").strip()
        if not name or not department:
            flash("Student name and department are required.", "danger")
            return render_template("register.html", student=student, editing=True)

        image_bytes = None
        image_data = request.form.get("image", "").strip()
        if image_data:
            try:
                header, encoded = image_data.split(",", 1)
                if header != "data:image/jpeg;base64":
                    raise ValueError("Capture the face again using the camera.")
                image_bytes = base64.b64decode(encoded, validate=True)
                if not image_bytes:
                    raise ValueError("The captured face image is empty.")
                if cv2.imdecode(
                    np.frombuffer(image_bytes, dtype=np.uint8),
                    cv2.IMREAD_COLOR,
                ) is None:
                    raise ValueError("The captured face image is invalid.")
            except (ValueError, binascii.Error):
                flash("Unable to read the captured face image. Please capture it again.", "danger")
                return render_template("register.html", student=student, editing=True)

        voice_samples = None
        voices_json = request.form.get("voices", "").strip()
        if voices_json:
            try:
                samples = json.loads(voices_json)
                if not isinstance(samples, list) or not samples:
                    raise ValueError("Record at least one voice sample.")
                voice_samples = []
                extensions = {
                    "audio/wav": "wav",
                    "audio/webm": "webm",
                    "audio/ogg": "ogg",
                    "audio/mp4": "mp4",
                }
                for sample in samples:
                    if not isinstance(sample, str):
                        raise ValueError("Invalid voice sample.")
                    header, encoded = sample.split(",", 1)
                    mime_type = header.split(";", 1)[0].removeprefix("data:")
                    extension = extensions.get(mime_type)
                    if not extension or ";base64" not in header:
                        raise ValueError("Unsupported voice sample format.")
                    audio_bytes = base64.b64decode(encoded, validate=True)
                    if not audio_bytes:
                        raise ValueError("A voice sample is empty.")
                    voice_samples.append((extension, audio_bytes))
            except (ValueError, TypeError, json.JSONDecodeError, binascii.Error):
                flash("Unable to read the voice samples. Please record them again.", "danger")
                return render_template("register.html", student=student, editing=True)

        voice_folder = config.VOICE_DATASET
        os.makedirs(voice_folder, exist_ok=True)
        staged_voice_files = []
        staged_face_file = None
        try:
            if image_bytes is not None:
                face_folder = os.path.join(config.FACE_DATASET, student.roll_number)
                os.makedirs(face_folder, exist_ok=True)
                file_descriptor, staged_face_file = tempfile.mkstemp(dir=face_folder)
                with os.fdopen(file_descriptor, "wb") as face_file:
                    face_file.write(image_bytes)

            if voice_samples is not None:
                for index, (extension, audio_bytes) in enumerate(voice_samples, start=1):
                    file_descriptor, staged_path = tempfile.mkstemp(
                        dir=voice_folder,
                        prefix=f".{student.roll_number}_{index}_",
                    )
                    with os.fdopen(file_descriptor, "wb") as audio_file:
                        audio_file.write(audio_bytes)
                    staged_voice_files.append((
                        staged_path,
                        f"{student.roll_number}_{index}.{extension}",
                    ))

            student.name = name
            student.department = department
            student.phone = request.form.get("phone", "").strip() or None
            student.email = request.form.get("email", "").strip() or None
            if image_bytes is not None:
                os.replace(
                    staged_face_file,
                    os.path.join(config.FACE_DATASET, student.roll_number, "face.jpg"),
                )
                staged_face_file = None
            if voice_samples is not None:
                replacement_names = {filename for _, filename in staged_voice_files}
                for staged_path, filename in staged_voice_files:
                    os.replace(staged_path, os.path.join(voice_folder, filename))
                student.voice_file = staged_voice_files[0][1]
                staged_voice_files.clear()
                for filename in os.listdir(voice_folder):
                    base_name = os.path.splitext(filename)[0]
                    is_student_sample = (
                        base_name == student.roll_number
                        or (
                            base_name.startswith(f"{student.roll_number}_")
                            and base_name[len(student.roll_number) + 1:].isdigit()
                        )
                    )
                    if is_student_sample and filename not in replacement_names:
                        os.remove(os.path.join(voice_folder, filename))

            db.session.commit()
        except Exception:
            db.session.rollback()
            app.logger.exception("Unable to update student %s", student.roll_number)
            flash("Unable to update student details. Please try again.", "danger")
            return render_template("register.html", student=student, editing=True), 500
        finally:
            if staged_face_file and os.path.exists(staged_face_file):
                os.remove(staged_face_file)
            for staged_path, _ in staged_voice_files:
                if os.path.exists(staged_path):
                    os.remove(staged_path)

        if image_bytes is not None:
            try:
                train_faces()
                reload_known_faces()
            except Exception:
                app.logger.exception("Face model retraining failed after editing student %s", student.roll_number)
                flash("Student details were updated, but face model retraining failed.", "warning")
                return redirect(url_for("dashboard"))

        flash("Student details updated successfully.", "success")
        return redirect(url_for("dashboard"))

    return render_template("register.html", student=student, editing=True)


# ==========================================
# Reset faces, voices and student data
@app.route("/reset", methods=["POST"])
@admin_required
def reset_data():
    try:
        # Delete face folders but keep the parent directory
        for student_dir in os.listdir(config.FACE_DATASET):
            student_path = os.path.join(config.FACE_DATASET, student_dir)
            if os.path.isdir(student_path):
                shutil.rmtree(student_path)
            elif os.path.isfile(student_path):
                os.remove(student_path)

        # Delete voice files
        for voice_file in os.listdir(config.VOICE_DATASET):
            voice_path = os.path.join(config.VOICE_DATASET, voice_file)
            if os.path.isfile(voice_path):
                os.remove(voice_path)

        # Remove student and attendance records
        Attendance.query.delete()
        Student.query.delete()
        db.session.commit()

        # Remove face recognition model file if present
        model_path = os.path.join("models", "face_encodings.pkl")
        if os.path.exists(model_path):
            os.remove(model_path)

        flash("All saved faces, voices and student records have been cleared.", "success")
    except Exception as e:
        db.session.rollback()
        flash(f"Unable to reset data: {e}", "danger")

    return redirect(url_for("home"))

# ==========================================
# Static media routes
@app.route("/faces/<roll>/<filename>")
def serve_face_image(roll, filename):
    return send_from_directory(
        os.path.join(config.FACE_DATASET, roll),
        filename
    )


@app.route("/voices/<filename>")
def serve_voice_file(filename):
    return send_from_directory(
        config.VOICE_DATASET,
        filename
    )

# ==========================================
# Face recognition API for auto-fill
@app.route("/api/recognize_face", methods=["POST"])
@grade_access_required
def recognize_face():
    data = request.get_json() or {}
    image_data = data.get("image")

    teacher_grade = session.get("teacher_grade")
    if not teacher_grade:
        return jsonify({
            "recognized": False,
            "message": "Select a grade before starting face recognition."
        }), 403

    if not image_data:
        return jsonify({"recognized": False, "message": "No image data provided."}), 400

    try:
        header, encoded = image_data.split(",", 1)
        image_bytes = base64.b64decode(encoded)
        np_arr = np.frombuffer(image_bytes, np.uint8)
        img = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)

        if img is None:
            raise ValueError("Invalid image data")

        rgb_img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        face_locations = face_recognition.face_locations(rgb_img)
        if len(face_locations) > 1:
            return jsonify({
                "recognized": False,
                "ambiguous": True,
                "face_count": len(face_locations),
                "message": "More than one person is in view. Ensure only the student is in frame and try again."
            })
        face_encodings = face_recognition.face_encodings(rgb_img, face_locations)

        if not face_encodings:
            return jsonify({"recognized": False, "message": "No face detected."})

        face_encoding = face_encodings[0]
        candidate_indices = [
            index for index, roll_number in enumerate(known_face_names)
            if (student := Student.query.filter_by(roll_number=roll_number).first())
            and student.year == teacher_grade
        ]

        if not candidate_indices:
            return jsonify({
                "recognized": False,
                "message": "No registered faces found for the selected grade."
            })

        candidate_encodings = [known_face_encodings[index] for index in candidate_indices]
        distances = face_recognition.face_distance(candidate_encodings, face_encoding)

        if len(distances) == 0:
            return jsonify({"recognized": False, "message": "No known faces available."})

        best_candidate_idx = int(np.argmin(distances))
        best_distance = float(distances[best_candidate_idx])

        if best_distance > config.FACE_TOLERANCE:
            return jsonify({"recognized": False, "message": "Face not recognized."})

        roll_number = known_face_names[candidate_indices[best_candidate_idx]]
        student = Student.query.filter_by(roll_number=roll_number).first()

        if student:
            return jsonify({
                "recognized": True,
                "student": {
                    "name": student.name,
                    "roll_number": student.roll_number,
                    "department": student.department,
                    "year": student.year,
                    "phone": student.phone,
                    "email": student.email
                }
            })

        return jsonify({"recognized": True, "roll_number": roll_number, "message": "Face recognized but no student record exists."})
    except Exception as e:
        return jsonify({"recognized": False, "message": str(e)}), 500

# ==========================================
# Attendance Page
# ==========================================
@app.route("/attendance")
@grade_access_required
def attendance_page():
    if request.args.get("public") == "1":
        requested_grade = request.args.get("grade") or "11th"
        if requested_grade in TEACHER_GRADES:
            session["teacher_grade"] = requested_grade
            session["guest_attendance"] = True
    return render_template("attendance.html")


@app.route("/api/upload_attendance_photos", methods=["POST"])
@grade_access_required
def upload_attendance_photos():
    if not session.get("teacher_logged_in"):
        return jsonify({"success": False, "message": "Photo attendance is available to teachers only."}), 403

    photos = request.files.getlist("photos")
    if not photos or all(not photo.filename for photo in photos):
        return jsonify({"success": False, "message": "Choose at least one student photo."}), 400
    if len(photos) > MAX_ATTENDANCE_PHOTOS:
        return jsonify({
            "success": False,
            "message": f"Upload no more than {MAX_ATTENDANCE_PHOTOS} photos at once."
        }), 400

    teacher_grade = session["teacher_grade"]
    students_by_roll = {
        student.roll_number: student
        for student in Student.query.filter_by(year=teacher_grade).all()
    }
    candidate_encodings = []
    candidate_students = []
    for roll_number, encoding in zip(known_face_names, known_face_encodings):
        student = students_by_roll.get(str(roll_number))
        if student:
            candidate_encodings.append(encoding)
            candidate_students.append(student)

    photo_results = []
    for photo in photos:
        filename = photo.filename or "unnamed photo"
        result = {"filename": filename, "detected_faces": 0, "students": [], "error": None}
        try:
            image_bytes = photo.read(MAX_ATTENDANCE_PHOTO_BYTES + 1)
            if len(image_bytes) > MAX_ATTENDANCE_PHOTO_BYTES:
                result["error"] = "Photo exceeds the 10 MB limit."
                photo_results.append(result)
                continue
            if not image_bytes:
                result["error"] = "The selected file is empty."
                photo_results.append(result)
                continue

            image = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
            if image is None:
                result["error"] = "This file is not a supported image."
                photo_results.append(result)
                continue
            if image.shape[0] * image.shape[1] > 40_000_000:
                result["error"] = "Photo dimensions are too large to process."
                photo_results.append(result)
                continue

            rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            face_locations = face_recognition.face_locations(rgb_image)
            face_encodings = face_recognition.face_encodings(rgb_image, face_locations)
            result["detected_faces"] = len(face_encodings)

            for face_encoding in face_encodings:
                student = None
                if candidate_encodings:
                    distances = face_recognition.face_distance(candidate_encodings, face_encoding)
                    best_index = int(np.argmin(distances))
                    if float(distances[best_index]) <= config.FACE_TOLERANCE:
                        student = candidate_students[best_index]

                if not student:
                    result["students"].append({
                        "recognized": False,
                        "message": "Face not recognized in this class."
                    })
                    continue

                marked, message = AttendanceManager.mark_attendance(
                    student.roll_number,
                    identifier="roll",
                    verification_method="Photo Upload"
                )
                result["students"].append({
                    "recognized": True,
                    "name": student.name,
                    "roll_number": student.roll_number,
                    "attendance_marked": marked,
                    "message": message
                })
        except Exception:
            db.session.rollback()
            app.logger.exception("Unable to process attendance photo %s", filename)
            result["error"] = "Unable to process this photo. Try a different image."

        photo_results.append(result)

    return jsonify({
        "success": True,
        "message": "Photo upload processing complete.",
        "photos": photo_results
    })


@app.route("/attendance_calendar")
@grade_access_required
def attendance_calendar_page():
    return render_template("attendance_calendar.html")

# ==========================================
# Attendance API
# ==========================================
@app.route("/api/attendance")
@grade_access_required
def attendance_api():

    students = Student.query.filter_by(year=session["teacher_grade"]).all()
    student_ids = [student.id for student in students]
    attendance = Attendance.query.filter(
        Attendance.student_id.in_(student_ids)
    ).order_by(
        Attendance.created_at.desc()
    ).all() if student_ids else []

    data = []

    for item in attendance:

        student = Student.query.get(item.student_id)

        data.append({
            "name": student.name,
            "roll": student.roll_number,
            "department": student.department,
            "date": str(item.date),
            "time": str(item.time) if item.time else None,
            "status": item.status
        })

    return jsonify(data)


@app.route("/api/attendance_for_date")
@grade_access_required
def attendance_for_date():
    # Expects ?date=YYYY-MM-DD, defaults to today
    date_str = request.args.get("date")
    if date_str:
        try:
            target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        except Exception:
            return jsonify({"error": "Invalid date format. Use YYYY-MM-DD."}), 400
    else:
        target_date = datetime.utcnow().date()

    teacher_grade = session.get("teacher_grade")
    students = sorted(
        Student.query.filter_by(year=teacher_grade).all(),
        key=student_roll_number_key,
    )
    results = []
    for s in students:
        att = Attendance.query.filter_by(student_id=s.id, date=target_date).first()
        if att:
            results.append({
                "id": s.id,
                "name": s.name,
                "roll": s.roll_number,
                "department": s.department,
                "present": (att.status or "Present").casefold() == "present",
                "time": str(att.time) if att.time else None,
                "status": att.status or "Present"
            })
        else:
            results.append({
                "id": s.id,
                "name": s.name,
                "roll": s.roll_number,
                "department": s.department,
                "present": False,
                "time": None,
                "status": "Absent"
            })

    return jsonify({"date": str(target_date), "data": results})


@app.route("/api/recognize_voice", methods=["POST"])
@grade_access_required
def recognize_voice():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"recognized": False, "message": "A JSON object is required."}), 400

    voice_data = data.get("voice")

    if not voice_data:
        return jsonify({"recognized": False, "message": "Voice data is required."}), 400

    try:
        voice_bytes = decode_voice_data_url(voice_data)
    except ValueError as error:
        return jsonify({"recognized": False, "message": str(error)}), 400

    eligible_rolls = {
        roll_number
        for (roll_number,) in Student.query.filter_by(
            year=session["teacher_grade"]
        ).with_entities(Student.roll_number).all()
    }
    try:
        query_embedding = voice_embedding_from_bytes(voice_bytes)
        if query_embedding is None:
            return jsonify({
                "recognized": False,
                "message": "Unable to decode audio or extract usable speech.",
            }), 400
        matches = voice_match_scores(query_embedding, eligible_rolls)
    except VoiceModelUnavailable as error:
        app.logger.exception("Voice recognition model is unavailable.")
        return jsonify({
            "recognized": False,
            "message": str(error),
        }), 503

    if not matches:
        return jsonify({
            "recognized": False,
            "message": "No usable voice samples are enrolled for the selected grade.",
        }), 503

    roll_number, score = matches[0]
    if score <= config.VOICE_MATCH_THRESHOLD:
        return jsonify({
            "recognized": False,
            "message": (
                f"Voice similarity was not above the "
                f"{config.VOICE_MATCH_THRESHOLD:.0%} attendance threshold. "
                "Please try again."
            ),
            "score": score,
        })

    if not roll_number:
        return jsonify({"recognized": False, "message": "Voice not recognized."})

    student = Student.query.filter_by(roll_number=roll_number).first()
    if not student:
        return jsonify({"recognized": False, "message": "Matched voice but student record missing."})
    if student.year != session["teacher_grade"]:
        return jsonify({"recognized": False, "message": "Voice does not match a student in the selected grade."}), 403

    success, message = AttendanceManager.mark_attendance(
        student.roll_number,
        identifier="roll",
        verification_method="Voice Recognition",
    )
    return jsonify({
        "recognized": True,
        "student": {
            "name": student.name,
            "roll_number": student.roll_number,
            "department": student.department,
            "year": student.year,
            "phone": student.phone,
            "email": student.email
        },
        "attendance_marked": success,
        "message": message,
        "score": score
    })


@app.route("/api/voice_best_match", methods=["POST"])
@grade_access_required
def voice_best_match():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "a JSON object is required"}), 400

    voice_data = data.get("voice")
    if not voice_data:
        return jsonify({"error": "voice required"}), 400
    try:
        voice_bytes = decode_voice_data_url(voice_data)
    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    eligible_rolls = {
        roll_number
        for (roll_number,) in Student.query.filter_by(
            year=session["teacher_grade"]
        ).with_entities(Student.roll_number).all()
    }
    try:
        query_embedding = voice_embedding_from_bytes(voice_bytes)
        if query_embedding is None:
            return jsonify({"error": "unable to decode audio"}), 400
        matches = voice_match_scores(query_embedding, eligible_rolls)
    except VoiceModelUnavailable as error:
        app.logger.exception("Voice recognition model is unavailable.")
        return jsonify({"error": str(error)}), 503

    if not matches:
        return jsonify({
            "matched": False,
            "error": "No usable voice samples are enrolled for the selected grade.",
        }), 503

    roll, best_score = matches[0]
    student = Student.query.filter_by(roll_number=roll).first()
    if not student:
        return jsonify({"matched": False}), 200

    return jsonify({
        "matched": True,
        "student": {
            "name": student.name,
            "roll_number": student.roll_number,
            "department": student.department
        },
        "score": best_score
    })


@app.route("/api/mark_attendance_override", methods=["POST"])
@grade_access_required
def mark_attendance_override():
    data = request.get_json() or {}
    roll = data.get("roll_number")
    if not roll:
        return jsonify({"success": False, "message": "roll_number required"}), 400
    student = Student.query.filter_by(roll_number=roll).first()
    if not student or student.year != session["teacher_grade"]:
        return jsonify({"success": False, "message": "student not found"}), 404

    success, message = AttendanceManager.mark_attendance(student.roll_number, identifier="roll")
    status_code = 200 if success else 400
    return jsonify({"success": success, "message": message}), status_code


@app.route("/api/teacher/attendance-status", methods=["POST"])
@grade_access_required
def teacher_mark_attendance_status():
    is_admin = (
        session.get("admin_logged_in")
        and session.get("admin_username") == "admin"
    )
    if not session.get("teacher_logged_in") and not is_admin:
        return jsonify({
            "success": False,
            "message": "Only signed-in teachers and admins can manually mark Leave.",
        }), 403

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "message": "Please send a JSON object."}), 400

    roll_numbers = data.get("roll_numbers")
    if roll_numbers is None:
        roll_numbers = [data.get("roll_number")]
    if (
        not isinstance(roll_numbers, list)
        or not roll_numbers
        or any(not isinstance(roll_number, str) or not roll_number.strip() for roll_number in roll_numbers)
    ):
        return jsonify({"success": False, "message": "Choose at least one student to mark on Leave."}), 400
    roll_numbers = list(dict.fromkeys(roll_number.strip() for roll_number in roll_numbers))

    requested_status = data.get("status")
    if not isinstance(requested_status, str):
        return jsonify({"success": False, "message": "Choose Leave."}), 400

    status_by_key = {"leave": "Leave"}
    status = status_by_key.get(requested_status.strip().casefold())
    if status is None:
        return jsonify({"success": False, "message": "Teachers and admins may manually mark only Leave."}), 400

    date_text = data.get("date")
    if "date" in data and date_text not in (None, ""):
        if not isinstance(date_text, str):
            return jsonify({"success": False, "message": "Use a valid date in YYYY-MM-DD format."}), 400
        try:
            target_date = datetime.strptime(date_text, "%Y-%m-%d").date()
        except (TypeError, ValueError):
            return jsonify({"success": False, "message": "Use a valid date in YYYY-MM-DD format."}), 400
    else:
        target_date = datetime.now().date()
    today = datetime.now().date()
    if target_date > today:
        return jsonify({"success": False, "message": "Attendance cannot be marked for a future date."}), 400

    try:
        success, message, status_code = AttendanceManager.mark_leave_and_absent(
            roll_numbers,
            session["teacher_grade"],
            target_date,
        )
        if not success:
            return jsonify({"success": False, "message": message}), status_code
    except SQLAlchemyError:
        db.session.rollback()
        app.logger.exception("Unable to save teacher leave status.")
        return jsonify({
            "success": False,
            "message": "Unable to save Leave attendance right now. Please try again.",
        }), 500

    return jsonify({
        "success": True,
        "message": message,
    })


@app.route("/api/teacher/upload-attendance", methods=["POST"])
@grade_access_required
def teacher_upload_attendance():
    is_admin = (
        session.get("admin_logged_in")
        and session.get("admin_username") == "admin"
    )
    if not session.get("teacher_logged_in") and not is_admin:
        return jsonify({
            "success": False,
            "message": "Only signed-in teachers and admins can upload attendance.",
        }), 403

    data = request.get_json(silent=True)
    date_text = data.get("date") if isinstance(data, dict) else None
    if not isinstance(date_text, str):
        return jsonify({
            "success": False,
            "message": "Use a valid date in YYYY-MM-DD format.",
        }), 400
    try:
        target_date = datetime.strptime(date_text, "%Y-%m-%d").date()
    except ValueError:
        return jsonify({
            "success": False,
            "message": "Use a valid date in YYYY-MM-DD format.",
        }), 400
    if target_date > datetime.now().date():
        return jsonify({
            "success": False,
            "message": "Attendance cannot be uploaded for a future date.",
        }), 400

    try:
        synced_count = upload_attendance_month(target_date.year, target_date.month)
    except GoogleSheetsSyncError as error:
        app.logger.exception("Manual Google Sheets attendance upload failed.")
        return jsonify({
            "success": False,
            "message": f"Google Sheets upload failed: {error}",
        }), 502
    except SQLAlchemyError:
        db.session.rollback()
        app.logger.exception("Unable to update Google Sheets attendance sync status.")
        return jsonify({
            "success": False,
            "message": "Attendance was not fully uploaded. Please try again.",
        }), 500

    month_name = target_date.strftime("%B %Y")
    return jsonify({
        "success": True,
        "message": (
            f"Attendance for {month_name} uploaded to Google Sheets "
            f"({synced_count} record(s) synced)."
        ),
    })


@app.route("/api/google-sheets/upload-attendance", methods=["POST"])
@grade_access_required
def upload_attendance_to_google_sheets():
    is_admin = (
        session.get("admin_logged_in")
        and session.get("admin_username") == "admin"
    )
    if not session.get("teacher_logged_in") and not is_admin:
        return jsonify({
            "success": False,
            "message": "Only signed-in teachers and admins can upload attendance.",
        }), 403

    try:
        synced_count = sync_pending_attendance()
    except GoogleSheetsSyncError as error:
        app.logger.error("Google Sheets attendance upload failed: %s", error)
        return jsonify({
            "success": False,
            "message": f"Google Sheets attendance upload failed. {error}",
        }), 502
    except SQLAlchemyError as error:
        db.session.rollback()
        app.logger.exception("Google Sheets attendance upload failed.")
        return jsonify({
            "success": False,
            "message": f"Google Sheets attendance upload failed. {error}",
        }), 500

    if synced_count:
        message = (
            f"Uploaded {synced_count} attendance record(s) to Google Sheets."
        )
    else:
        message = "There is no new attendance waiting to upload."
    return jsonify({"success": True, "message": message})


@app.route("/api/mark_attendance", methods=["POST"])
@grade_access_required
def mark_attendance_api():
    data = request.get_json() or {}
    roll_number = data.get("roll_number")
    student_name = data.get("name")
    voice_data = data.get("voice")

    if not roll_number and not student_name:
        return jsonify({"success": False, "message": "roll_number or name is required."}), 400

    teacher_grade = session.get("teacher_grade")
    if roll_number:
        student = Student.query.filter_by(roll_number=roll_number).first()
        if not student or student.year != teacher_grade:
            return jsonify({
                "success": False,
                "message": "Student does not belong to the selected grade."
            }), 403

    # A confirmed face match is sufficient attendance even if voice recording
    # is unavailable or does not match. Roll/name is the face identity.
    if roll_number and not voice_data:
        success, message = AttendanceManager.mark_attendance(
            roll_number,
            identifier="roll",
            verification_method="Face Recognition",
        )
        return jsonify({
            "success": success,
            "message": message,
            "verification_method": "Face Recognition",
        }), 200 if success else 400

    if student_name and not voice_data:
        student = Student.query.filter_by(name=student_name).first()
        if not student or student.year != teacher_grade:
            return jsonify({
                "success": False,
                "message": "Student does not belong to the selected grade."
            }), 403
        success, message = AttendanceManager.mark_attendance(
            student.roll_number,
            identifier="roll",
            verification_method="Face Recognition",
        )
        return jsonify({
            "success": success,
            "message": message,
            "verification_method": "Face Recognition",
        }), 200 if success else 400

    try:
        header, encoded = voice_data.split(",", 1)
        voice_bytes = base64.b64decode(encoded)
    except Exception:
        return jsonify({"success": False, "message": "Invalid voice data."}), 400

    # If roll_number was provided by face recognition, a missing or mismatched
    # voice sample must not cancel an otherwise valid face match.
    score = None
    if roll_number:
        voice_verified = False
        if len(voice_bytes) >= 1000:
            matched_roll, score = match_voice(
                voice_bytes,
                eligible_rolls={str(roll_number)},
                threshold=config.VOICE_FACE_MATCH_THRESHOLD,
            )
            voice_verified = matched_roll == str(roll_number)

        success, message = AttendanceManager.mark_attendance(
            roll_number,
            identifier="roll",
            verification_method="Face + Voice" if voice_verified else "Face Recognition",
        )
        status_code = 200 if success else 400
        resp = {
            "success": success,
            "message": message,
            "voice_verified": voice_verified,
            "verification_method": "Face + Voice" if voice_verified else "Face Recognition",
        }
    else:
        # When only name is provided, perform voice match and then mark attendance by name
        matched_roll, score = match_voice(voice_bytes)
        if not matched_roll:
            return jsonify({"success": False, "message": "Voice did not match any registered student."}), 400

        student = Student.query.filter_by(roll_number=matched_roll).first()
        if not student:
            return jsonify({"success": False, "message": "Matched voice but student record missing."}), 400
        if student.year != teacher_grade:
            return jsonify({
                "success": False,
                "message": "Voice does not match a student in the selected grade."
            }), 403

        success, message = AttendanceManager.mark_attendance(
            student.roll_number,
            identifier="roll",
            verification_method="Voice Recognition",
        )
        status_code = 200 if success else 400
        resp = {
            "success": success,
            "message": message,
            "voice_verified": True,
            "verification_method": "Voice Recognition",
        }

    if score is not None:
        resp["score"] = score
    return jsonify(resp), status_code

# ==========================================
# Student API
# ==========================================
@app.route("/api/students")
@grade_access_required
def students_api():

    students = sorted(
        Student.query.filter_by(year=session["teacher_grade"]).all(),
        key=student_roll_number_key,
    )

    data = []

    for student in students:

        data.append({
            "id": student.id,
            "name": student.name,
            "roll": student.roll_number,
            "department": student.department,
            "year": student.year
        })

    return jsonify(data)

# ==========================================
# Delete Student
# ==========================================
@app.route("/api/delete_student", methods=["POST"])
@admin_required
def delete_student_api():
    data = request.get_json() or {}
    roll_number = data.get("roll_number")
    teacher_grade = session.get("teacher_grade")

    if not roll_number:
        return jsonify({"success": False, "message": "roll_number is required."}), 400
    if not teacher_grade:
        return jsonify({"success": False, "message": "Select a class before deleting a student."}), 403

    try:
        student = Student.query.filter_by(
            roll_number=roll_number,
            year=teacher_grade
        ).first()
        if not student:
            return jsonify({"success": False, "message": "Student not found."}), 404

        # Delete all attendance records for this student
        Attendance.query.filter_by(student_id=student.id).delete()

        # Delete face folder
        face_folder = os.path.join(config.FACE_DATASET, roll_number)
        if os.path.isdir(face_folder):
            shutil.rmtree(face_folder)

        # Delete all voice files for this student
        for filename in os.listdir(config.VOICE_DATASET):
            base = os.path.splitext(filename)[0]
            if "_" in base:
                prefix = base.rsplit("_", 1)[0]
                if prefix == roll_number:
                    voice_path = os.path.join(config.VOICE_DATASET, filename)
                    if os.path.isfile(voice_path):
                        os.remove(voice_path)

        # Delete student record
        db.session.delete(student)
        db.session.commit()

        # Retrain face model
        try:
            train_faces()
            reload_known_faces()
        except Exception as e:
            print(f"Face retraining after deletion failed: {e}")

        return jsonify({"success": True, "message": f"Student {roll_number} deleted successfully."}), 200

    except Exception as e:
        db.session.rollback()
        return jsonify({"success": False, "message": str(e)}), 500

# ==========================================
# About API
# ==========================================
@app.route("/api/info")
def info():

    return jsonify({

        "Project": "AI Attendance System",

        "Version": "1.0",

        "Developer": "Piyush",

        "Technology": "Flask + OpenCV + Face Recognition + Voice Recognition"

    })

# ==========================================
# Run Server
# ==========================================
if __name__ == "__main__":
    app.run(
        debug=os.getenv("FLASK_DEBUG", "0").lower() in {"1", "true", "yes"},
        host="0.0.0.0",
        port=config.PORT,
        ssl_context="adhoc" if config.ENABLE_HTTPS else None
    )