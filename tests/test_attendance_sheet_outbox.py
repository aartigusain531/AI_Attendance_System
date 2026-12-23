from datetime import date, datetime, time

import pytest
from flask import Flask

import config
from integrations.google_sheets import (
    GoogleSheetsSyncError,
    enqueue_existing_attendance,
    sync_pending_attendance,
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


def test_manual_sync_uploads_all_queued_attendance_without_delay(
    attendance_app, monkeypatch
):
    app, student_id = attendance_app
    monkeypatch.setattr(config, "GOOGLE_SHEETS_CREDENTIALS_FILE", "service-account.json")
    monkeypatch.setattr(config, "GOOGLE_SHEETS_SPREADSHEET_ID", "spreadsheet-id")
    monkeypatch.setattr("integrations.google_sheets._build_service", lambda _: object())
    uploaded_ids = []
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
            created_at=datetime(2026, 12, 8, 9, 0),
        )
        recent_record = Attendance(
            student_id=student_id,
            date=date(2026, 12, 9),
            time=time(9, 0),
            created_at=datetime.utcnow(),
        )
        db.session.add_all([old_record, recent_record])
        db.session.flush()
        db.session.add_all([
            AttendanceSheetSync(attendance_id=old_record.id),
            AttendanceSheetSync(attendance_id=recent_record.id),
        ])
        db.session.commit()

        assert sync_pending_attendance() == 2
        assert uploaded_ids == [old_record.id, recent_record.id]
        assert db.session.get(AttendanceSheetSync, old_record.id).synced_at is not None
        assert db.session.get(AttendanceSheetSync, recent_record.id).synced_at is not None


def test_manual_sync_requires_google_sheets_configuration(attendance_app):
    app, _student_id = attendance_app

    with app.app_context(), pytest.raises(GoogleSheetsSyncError, match="not configured"):
        sync_pending_attendance()


def test_manual_sync_uploads_recent_attendance_immediately(attendance_app, monkeypatch):
    app, student_id = attendance_app
    monkeypatch.setattr(config, "GOOGLE_SHEETS_CREDENTIALS_FILE", "service-account.json")
    monkeypatch.setattr(config, "GOOGLE_SHEETS_SPREADSHEET_ID", "spreadsheet-id")
    monkeypatch.setattr("integrations.google_sheets._build_service", lambda _: object())
    sync_calls = []
    monkeypatch.setattr(
        "integrations.google_sheets.sync_attendance_rows",
        lambda service, spreadsheet_id, gid, records: (
            sync_calls.append(records) or len(records)
        ),
    )

    with app.app_context():
        record = Attendance(
            student_id=student_id,
            date=date.today(),
            time=time(9, 0),
        )
        db.session.add(record)
        db.session.flush()
        db.session.add(AttendanceSheetSync(attendance_id=record.id))
        db.session.commit()

        assert sync_pending_attendance() == 1
        assert sync_calls == [[record]]
        assert db.session.get(AttendanceSheetSync, record.id).synced_at is not None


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
