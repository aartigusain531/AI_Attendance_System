from datetime import date, datetime, time, timedelta

import pytest
from flask import Flask

import config
from integrations.google_sheets import (
    GoogleSheetsSyncError,
    enqueue_existing_attendance,
    sync_attendance_month,
    sync_pending_attendance,
    upload_attendance_month,
)
from models.attendance import AttendanceManager
from models.database import (
    Attendance,
    AttendanceSheetSync,
    Student,
    db,
)


@pytest.fixture
def attendance_app(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "GOOGLE_SHEETS_CREDENTIALS_FILE", "")
    monkeypatch.setattr(config, "GOOGLE_SHEETS_SPREADSHEET_ID", "")

    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{tmp_path / 'test.db'}"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    db.init_app(app)
    with app.app_context():
        db.create_all()
        student = Student(
            name="Student",
            roll_number="R1",
            department="Science",
            year="11th",
        )
        db.session.add(student)
        db.session.commit()
        student_id = student.id

    yield app, student_id

    with app.app_context():
        db.session.remove()


def test_new_attendance_is_queued_for_sync(attendance_app, monkeypatch):
    app, student_id = attendance_app
    monkeypatch.setattr(config, "GOOGLE_SHEETS_CREDENTIALS_FILE", "service-account.json")
    monkeypatch.setattr(config, "GOOGLE_SHEETS_SPREADSHEET_ID", "spreadsheet-id")
    monkeypatch.setattr(
        "models.attendance.sync_pending_attendance",
        lambda: pytest.fail("attendance should not sync immediately"),
        raising=False,
    )

    with app.app_context():
        student = db.session.get(Student, student_id)
        success, message = AttendanceManager.mark_attendance(student)

        assert success
        assert "Click Upload Attendance" in message
        assert Attendance.query.count() == 1
        assert AttendanceSheetSync.query.count() == 1
        assert AttendanceSheetSync.query.first().synced_at is None


def test_mark_leave_marks_all_other_unmarked_students_absent(attendance_app):
    app, leave_student_id = attendance_app
    target_date = date.today()

    with app.app_context():
        leave_student = db.session.get(Student, leave_student_id)
        present_student = Student(
            name="Present Student",
            roll_number="R2",
            department="Science",
            year="11th",
        )
        absent_student = Student(
            name="Absent Student",
            roll_number="R3",
            department="Science",
            year="11th",
        )
        db.session.add_all([present_student, absent_student])
        db.session.flush()
        db.session.add(Attendance(
            student_id=present_student.id,
            date=target_date,
            time=time(9, 0),
            status="Present",
            verification_method="Face + Voice",
        ))
        db.session.commit()

        success, message, status_code = AttendanceManager.mark_leave_and_absent(
            [leave_student.roll_number],
            "11th",
            target_date,
        )

        assert success
        assert status_code == 200
        assert "marked Leave" in message
        records = {
            record.student_id: record.status
            for record in Attendance.query.filter_by(date=target_date).all()
        }
        assert records[leave_student.id] == "Leave"
        assert records[present_student.id] == "Present"
        assert records[absent_student.id] == "Absent"

def test_sync_waits_until_attendance_is_at_least_30_minutes_old(
    attendance_app, monkeypatch
):
    app, student_id = attendance_app
    monkeypatch.setattr(config, "GOOGLE_SHEETS_CREDENTIALS_FILE", "service-account.json")
    monkeypatch.setattr(config, "GOOGLE_SHEETS_SPREADSHEET_ID", "spreadsheet-id")
    monkeypatch.setattr("integrations.google_sheets._build_service", lambda _: object())
    uploaded_ids = []
    monkeypatch.setattr(
        "integrations.google_sheets.sync_attendance_month",
        lambda *args: None,
    )
    monkeypatch.setattr(
        "integrations.google_sheets.sync_attendance_rows",
        lambda service, spreadsheet_id, gid, records: (
            uploaded_ids.extend(record.id for record in records) or len(records)
        ),
    )

    with app.app_context():
        old_record = Attendance(
            student_id=student_id,
            date=date(2026, 12, 8),
            time=time(9, 0),
            created_at=datetime.utcnow() - timedelta(minutes=31),
        )
        recent_record = Attendance(
            student_id=student_id,
            date=date(2026, 12, 9),
            time=time(9, 0),
            created_at=datetime.utcnow() - timedelta(minutes=1),
        )
        db.session.add_all([old_record, recent_record])
        db.session.flush()
        db.session.add_all([
            AttendanceSheetSync(attendance_id=old_record.id),
            AttendanceSheetSync(attendance_id=recent_record.id),
        ])
        db.session.commit()

        assert sync_pending_attendance() == 1
        assert uploaded_ids == [old_record.id]
        assert db.session.get(AttendanceSheetSync, old_record.id).synced_at is not None
        assert db.session.get(AttendanceSheetSync, recent_record.id).synced_at is None


def test_manual_month_upload_requires_google_sheets_configuration(attendance_app):
    app, _student_id = attendance_app

    with app.app_context(), pytest.raises(
        GoogleSheetsSyncError, match="Configure Google Sheets"
    ):
        upload_attendance_month(date.today().year, date.today().month)


def test_manual_sync_refreshes_current_month_without_pending_records(
    attendance_app, monkeypatch
):
    app, _student_id = attendance_app
    monkeypatch.setattr(config, "GOOGLE_SHEETS_CREDENTIALS_FILE", "service-account.json")
    monkeypatch.setattr(config, "GOOGLE_SHEETS_SPREADSHEET_ID", "spreadsheet-id")
    monkeypatch.setattr("integrations.google_sheets._build_service", lambda _: object())
    refreshes = []
    monkeypatch.setattr(
        "integrations.google_sheets.sync_attendance_month",
        lambda service, spreadsheet_id, gid, year, month: refreshes.append(
            (year, month)
        ),
    )

    with app.app_context():
        assert sync_pending_attendance() == 0

    today = date.today()
    assert refreshes == [(today.year, today.month)]


def test_existing_attendance_is_enqueued_only_once(attendance_app, monkeypatch):
    app, student_id = attendance_app
    monkeypatch.setattr(config, "GOOGLE_SHEETS_CREDENTIALS_FILE", "service-account.json")
    monkeypatch.setattr(config, "GOOGLE_SHEETS_SPREADSHEET_ID", "spreadsheet-id")

    with app.app_context():
        record = Attendance(
            student_id=student_id,
            date=date(2026, 12, 8),
            time=time(9, 0),
        )
        db.session.add(record)
        db.session.commit()

        enqueue_existing_attendance()
        enqueue_existing_attendance()

        assert AttendanceSheetSync.query.count() == 1
        assert AttendanceSheetSync.query.first().attendance_id == record.id


def test_manual_month_upload_includes_recent_records_and_keeps_them_synced(
    attendance_app, monkeypatch
):
    app, student_id = attendance_app
    monkeypatch.setattr(config, "GOOGLE_SHEETS_CREDENTIALS_FILE", "service-account.json")
    monkeypatch.setattr(config, "GOOGLE_SHEETS_SPREADSHEET_ID", "spreadsheet-id")
    monkeypatch.setattr(config, "GOOGLE_SHEETS_GID", "0")
    service = object()
    monkeypatch.setattr("integrations.google_sheets._build_service", lambda _: service)
    monkeypatch.setattr(
        "integrations.google_sheets._ensure_month_worksheet",
        lambda service, spreadsheet_id, gid, year, month, headers: (
            date(year, month, 1).strftime("%B %Y")
        ),
    )
    uploaded_values = []
    monkeypatch.setattr(
        "integrations.google_sheets._write_monthly_values",
        lambda service, spreadsheet_id, title, values: uploaded_values.append(values),
    )

    today = date.today()
    with app.app_context():
        record = Attendance(
            student_id=student_id,
            date=today,
            time=time(9, 0),
            created_at=datetime.utcnow(),
        )
        db.session.add(record)
        db.session.commit()

        assert upload_attendance_month(today.year, today.month) == 1
        day_column = 2 + today.day - 1
        assert uploaded_values[0][1][day_column] == "P"
        sync_entry = db.session.get(AttendanceSheetSync, record.id)
        assert sync_entry.synced_at is not None

        sync_attendance_month(service, "spreadsheet-id", 0, today.year, today.month)
        assert uploaded_values[1][1][day_column] == "P"
