from datetime import date, time

import pytest
from flask import Flask

import config
from integrations.google_sheets import enqueue_existing_attendance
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


def test_new_attendance_is_queued_for_sync(attendance_app):
    app, student_id = attendance_app

    with app.app_context():
        student = db.session.get(Student, student_id)
        success, _ = AttendanceManager.mark_attendance(student)

        assert success
        assert Attendance.query.count() == 1
        assert AttendanceSheetSync.query.count() == 1
        assert AttendanceSheetSync.query.first().synced_at is None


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
