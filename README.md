# AI Attendance System - Pure Python Flask Application

**100% Python Application** - Built with Flask, OpenCV, and Face Recognition

## 🚀 Quick Start

### Prerequisites
- Python 3.11 (recommended for the pinned computer-vision dependencies)
- pip (Python package manager)

### Installation

```bash
# Navigate to project directory
cd AI_Attendance_System

# Create and activate an isolated environment
python3.11 -m venv .venv
source .venv/bin/activate

# Install dependencies inside the environment
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# If .env does not exist yet, copy the template and edit it
cp -n .env.example .env

# Run the application
python app.py
```

The app loads `.env` from the project root automatically. Values already set
in the shell or hosting environment take precedence. Keep credentials and
other private values in `.env`; do not commit that file. `.env.example`
documents the available settings.

Ubuntu 26.04 ships Python 3.14 by default, which is not compatible with this
project's pinned computer-vision dependencies. If `python3.11` is unavailable,
install a managed Python 3.11 without replacing the system Python:

```bash
python3 -m venv "$HOME/.cache/ai-attendance-uv"
"$HOME/.cache/ai-attendance-uv/bin/python" -m pip install uv
"$HOME/.cache/ai-attendance-uv/bin/uv" python install 3.11
"$HOME/.cache/ai-attendance-uv/bin/uv" venv --seed --python 3.11 .venv
"$HOME/.cache/ai-attendance-uv/bin/uv" pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python app.py
```

**Access the application:** https://localhost:5001

The server listens on `0.0.0.0` on fixed local port `5001`. Local development
uses Flask's temporary HTTPS certificate so camera and microphone access also
works from another device on the same network. Open the `https://` address
printed by the launcher and accept the browser's certificate warning once.
Set `ENABLE_HTTPS=0` only when HTTPS is terminated by a reverse proxy or
hosting platform.

---

## 📋 Features

✅ **Admin Authentication** - Secure login system  
✅ **Student Registration** - Register students with face and voice  
✅ **Face Recognition** - Automatic student identification  
✅ **Voice Recognition** - Voice-based verification  
✅ **Attendance Marking** - Automatic and manual attendance  
✅ **Teacher Photo Attendance** - Mark attendance from a single student photo, multiple photos, or a group photo
✅ **Dashboard** - Real-time attendance statistics  
✅ **Attendance Assistant** - Ask natural-language questions about live student and attendance records
✅ **System Assistant** - Ask homepage questions about features, attendance workflows, permissions, and troubleshooting
✅ **Reports** - Generate attendance reports  
✅ **OTP Authentication** - Email-based OTP verification  

---

## 📁 Project Structure

```
AI_Attendance_System/
├── app.py                 # Main Flask application
├── config.py             # Configuration settings
├── requirements.txt      # Python dependencies
├── setup.py              # Python package setup
├── setup_admin.py         # Create the administrator account
│
├── models/
│   ├── database.py       # SQLAlchemy models
│   ├── attendance.py     # Attendance management
│   ├── face.py           # Face recognition
│   ├── train_face.py     # Face model training
│   └── voice_embeddings.py # Lightweight speaker embeddings
│
├── scripts/
│   └── train_voice_model.py # Build local voice enrollment profiles
│
├── assistant/
│   ├── attendance_assistant.py # Live database-backed attendance Q&A
│   └── system_assistant.py     # System help assistant
│
├── templates/            # Flask HTML templates
│   ├── index.html
│   ├── login.html
│   ├── register.html
│   ├── dashboard.html
│   ├── attendance.html
│   ├── attendance_calendar.html
│   ├── manage_teachers.html
│   └── teacher_grade.html
│
├── static/
│   ├── css/style.css     # Styling
│   └── js/               # Client-side and media-permission logic
│
└── dataset/
    ├── faces/            # Face images
    └── voices/           # Voice samples
```

---

## 🔧 Configuration

Edit `config.py` to customize:

```python
# Database
DATABASE_NAME = "attendance.db"

# Flask
SECRET_KEY = "AI_Attendance_System_2026"

# Face Recognition
FACE_TOLERANCE = 0.45
MODEL_TYPE = "hog"  # Use "cnn" for GPU

# Voice Recognition
SAMPLE_RATE = 16000
VOICE_MATCH_THRESHOLD = 0.28
VOICE_MATCH_MARGIN = 0.02
VOICE_FACE_MATCH_THRESHOLD = 0.28

# SMTP (Email)
SMTP_SERVER = os.getenv("SMTP_SERVER", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
```

Face recognition is the primary attendance check. Voice is recorded for 15
seconds and used only when face recognition cannot identify a student. Voice
matching requires the best cosine-similarity score to pass
`VOICE_MATCH_THRESHOLD` and to beat the next candidate by
`VOICE_MATCH_MARGIN`. These scores are similarities, not probabilities.

### Voice enrollment and model preparation

The voice embedder is the pretrained WeSpeaker ResNet34-LM model, run locally
with ONNX Runtime on the CPU. Its model file is approximately 26.5 MB; the app
does not install PyTorch. The first voice request downloads the model to
`VOICE_MODEL_CACHE_DIR` and checks its SHA-256 before using it. To download it
and build the local student voice profiles before starting attendance, run:

```bash
python scripts/train_voice_model.py
```

This command does not fine-tune the pretrained speaker model. It extracts
embeddings from the student recordings in `dataset/voices/` and saves a local
profile cache; new or replaced recordings automatically invalidate that cache
and are re-embedded. The registration form accepts up to five separate
15-second samples and requires at least three when adding or replacing voice
recordings. Record different phrases in separate takes.

The current fallback thresholds were checked using leave-one-recording-out
comparisons for the four students with multiple existing recordings. That small
check does not measure false acceptance for unregistered speakers. Collect
several samples per student and validate with separate enrolled and
unenrolled-speaker recordings before changing the thresholds.

The model is trained on VoxCeleb; its published license is Creative Commons
Attribution 4.0. See the
[WeSpeaker model card](https://huggingface.co/onnx-community/wespeaker-voxceleb-resnet34-LM)
and [WeSpeaker project](https://github.com/wenet-e2e/wespeaker) for attribution
and model details.

For Raspberry Pi, use a 64-bit Raspberry Pi OS and a supported 64-bit Python.
ONNX Runtime and the Kaldi-compatible filterbank dependency provide ARM64
wheels; inference is CPU-only and limited to one thread. The speaker model is
downloaded separately from the source code and kept with the voice dataset.
The 4 GB configuration is designed to avoid PyTorch and large language/audio
models, but should still be load-tested on the target Pi alongside face
recognition.

### Google Sheets attendance sync

The app can sync existing and newly marked attendance to a Google Sheet. Create
a Google Cloud service account, enable the Google Sheets API, and share the
spreadsheet with the service account's `client_email` with **Editor** access.
Keep its JSON key outside the repository. The public “Anyone with the link”
setting does not grant write access. Set `GOOGLE_SHEETS_CREDENTIALS_FILE` and
`GOOGLE_SHEETS_SPREADSHEET_ID` in `.env`; the supplied spreadsheet ID is shown
in `.env.example`. Set `GOOGLE_SHEETS_GID` if the initial worksheet tab is not
the first tab.

`GOOGLE_SHEETS_GID` selects the initial worksheet tab (`gid` in its URL;
defaults to `0`). The app creates a separate worksheet for each month, with
one row per registered student, a column for each date, and present/absent
totals. Date cells use `P` for present and `A` for absent. Weekdays (Monday
through Friday) are counted as working days; weekends are not counted, and
there is currently no holiday calendar. The working-day total is not shown as
a separate column. The current date remains provisional until the next day
when calculating absences.

Attendance is first saved locally. A background worker uploads the relevant
monthly table after queued attendance has been in SQLite for at least 30
minutes, checking for eligible records every minute. If Google is temporarily
unavailable, records remain queued and the worker retries on its next check.
The delay can be changed with `GOOGLE_SHEETS_SYNC_INTERVAL_SECONDS`. Sync
errors are logged; the local database remains authoritative. Teachers and
admins can also click **Upload Attendance** in the attendance calendar to
immediately upload the selected month's table, including recent records.
Selected Leave checkboxes are saved before the upload.

---

## 📊 API Endpoints

### Admin Routes
- `GET /` - Start attendance directly for 11th grade
- `GET /home` - Welcome page with admin and teacher login links
- `GET /login` - Admin login
- `POST /login` - Login verification
- `GET /teacher-login` - Teacher login
- `GET /teacher-grade` - Select an available grade
- `GET /admin/teachers` - Create teacher accounts and assign multiple grades
- `GET /logout` - Logout
- `GET /dashboard` - Dashboard for the selected grade
- Teachers can mark attendance from the dashboard by uploading one photo or a bulk selection; recognized faces are limited to the selected grade. Admin attendance remains camera and microphone based.

The only administrator username is `admin`; other administrator accounts are removed during database initialization and when `setup_admin.py` is run. Admin credentials work only on `/login`. Admins can create teacher accounts from **Manage Teachers**, assign one or more grades, update assignments later, and delete teacher accounts. Teacher accounts are stored separately and their credentials work only on `/teacher-login`, where teachers can select only grades assigned to their account.

### Student Routes
- `GET /register` - Registration form
- `POST /register` - Register student
- `GET /attendance` - Attendance page

### API Endpoints
- `POST /api/otp/send` - Send OTP
- `POST /api/otp/verify` - Verify OTP
- `POST /api/recognize_face` - Face recognition
- `POST /api/recognize_voice` - Voice recognition
- `POST /api/mark_attendance` - Mark attendance
- `POST /api/upload_attendance_photos` - Teacher-only single or bulk photo attendance for the selected grade
- `POST /api/delete_student` - Delete student
- `POST /api/attendance-assistant` - Answer an admin's attendance question from the live database for the selected grade
- `POST /api/system-assistant` - Answer system help questions; live student data is returned only to authorized accounts with a selected grade
- `GET /api/info` - API information

The dashboard assistant reads the current student and attendance tables for
the selected grade each time it answers. Absences are calculated from the
registered-student roster and that date's attendance records; it does not
maintain a separate copy of the data or send student information to an
external AI service. Questions can include a date in `YYYY-MM-DD` format.

The homepage System Assistant provides local guidance for setup, accounts,
grades, student registration, camera and voice verification, attendance,
reports, privacy, and troubleshooting. It does not require an AI API key or
send questions to an external service. Live student information is returned
only to an authorized account with access to the selected grade.

---

## 🗄️ Database

Automatically creates SQLite database (`attendance.db`) with:
- **Students** - Student information
- **Attendance** - Attendance records
- **Admins** - Admin accounts
- **Teachers** - Teacher accounts and assigned grades

---

## 🔐 Setup Admin Account

```bash
python3 setup_admin.py
```

Default credentials:
- Username: `admin`
- Password: `admin123`

---

## 🐛 Troubleshooting

### Port Already in Use
```bash
# Kill process on port 5000
sudo fuser -k 5000/tcp

# Or run on different port
python3 app.py --port 5001
```

### Import Errors
```bash
# Reinstall dependencies
python3 -m pip install -r requirements.txt --break-system-packages --force-reinstall
```

### Camera/Microphone Issues
- Ensure webcam is connected
- Use Chrome's address bar lock icon to set Camera and Microphone to **Allow**, then reload.
- `localhost` works over HTTP. A phone or another computer must use HTTPS; plain `http://192.168.x.x:5000` is blocked by Chrome by design.
- On the server computer, open `https://localhost:5001` and accept the development certificate warning. On another device, open `https://<server-ip>:5001` using the server's LAN IP, accept the warning, then allow Camera and Microphone. If the page does not load, allow TCP port 5001 through the server firewall. For Google Cloud Run, keep `ENABLE_HTTPS=0`; Cloud Run provides HTTPS at its public URL.
- Camera and microphone permission cannot be silently forced by a website. Chrome requires the user to approve it for privacy and security.
- Update OpenCV: `pip install opencv-python --upgrade`

---

## 📱 Development

### Running in Debug Mode
```bash
export FLASK_ENV=development
export FLASK_DEBUG=1
python3 app.py
```

### Testing
```bash
python3 -m pytest tests/
```

---

## 🚀 Deployment

### Production Setup
```bash
# Install dependencies, including Gunicorn
python3 -m pip install -r requirements.txt

# Run with Gunicorn
PORT=5000 gunicorn --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 180 app:app
```

### Google Cloud Run

Cloud Run is the recommended Google deployment target:

```bash
gcloud auth login
gcloud config set project YOUR_PROJECT_ID
gcloud builds submit --tag gcr.io/YOUR_PROJECT_ID/ai-attendance
gcloud run deploy ai-attendance \
    --image gcr.io/YOUR_PROJECT_ID/ai-attendance \
    --region YOUR_REGION \
    --allow-unauthenticated \
    --set-env-vars SECRET_KEY="REPLACE_WITH_A_LONG_RANDOM_VALUE",ENABLE_HTTPS=0
```

Cloud Run's local filesystem is temporary. SQLite, uploaded faces, voices,
and reports are suitable for local development only. For production, set
`DATABASE_URL` to managed PostgreSQL/Cloud SQL and move dataset/report files
to durable object storage or a mounted persistent volume. The application
reads `DATABASE_URL`, `DATASET_FOLDER`, `UPLOAD_FOLDER`, and `REPORT_FOLDER`
from the environment.

Cloud Run supplies `PORT` automatically. The included `Dockerfile` starts
Gunicorn on that port and exposes `/healthz` and `/readyz`.

### Docker
```bash
# Build image
docker build -t ai-attendance .

# Persist student records, enrollment samples, and the downloaded voice model
docker volume create ai-attendance-data
docker run --env PORT=8080 \
    --env DATABASE_NAME=/data/attendance.db \
    --env DATASET_FOLDER=/data/dataset \
    --volume ai-attendance-data:/data \
    -p 5000:8080 ai-attendance
```

---

## 📝 Requirements

- **Flask** - Web framework
- **Flask-SQLAlchemy** - Database ORM
- **OpenCV** - Computer vision
- **face_recognition** - Face detection
- **scipy** - Audio processing
- **Pillow** - Image processing
- **sounddevice** - Audio input

Full list: See `requirements.txt`

---

## 📄 License

MIT License - See LICENSE file

---

## 👨‍💻 Author

**Piyush** - AI Attendance System Developer

---

## 💡 Tips

- Use **"hog"** model for CPU (faster)
- Use **"cnn"** model for GPU (more accurate)
- Train faces regularly for better recognition
- Store voice samples in WAV format
- Backup database regularly

---

## ✅ Checklist

- [ ] Install Python 3.8+
- [ ] Install dependencies
- [ ] Run setup_admin.py
- [ ] Start Flask app
- [ ] Access http://localhost:5000
- [ ] Login with admin credentials
- [ ] Register test student
- [ ] Test face/voice recognition

---

**Questions?** Check the logs in terminal for detailed error messages.
