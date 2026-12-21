from datetime import date, datetime, time

import pytest
from flask import Flask

from assistant.attendance_assistant import (
    answer_attendance_question,
    is_attendance_chart_question,
    is_all_grades_attendance_question,
    is_all_attendance_details_question,
    is_least_attendance_question,
    is_live_attendance_question,
    monthly_attendance_chart_data,
)
from models.attendance import AttendanceManager
from models.database import Attendance, AttendanceSheetSync, Student, db


@pytest.fixture
def attendance_app(tmp_path):
    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{tmp_path / 'attendance.db'}"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    db.init_app(app)

    with app.app_context():
        db.create_all()
        students = [
            Student(name="High Count", roll_number="01", department="AI", year="11th"),
            Student(name="Low Count A", roll_number="02", department="AI", year="11th"),
            Student(name="Low Count B", roll_number="03", department="AI", year="11th"),
            Student(name="Other Grade", roll_number="04", department="AI", year="10th"),
            Student(name="Naman Krishn Dhyani", roll_number="11", department="AI", year="11th"),
        ]
        db.session.add_all(students)
        db.session.flush()
        db.session.add_all([
            Attendance(
                student_id=students[0].id,
                date=date(2026, 12, 15),
                time=time(9, 0),
            ),
            Attendance(
                student_id=students[0].id,
                date=date(2026, 12, 16),
                time=time(9, 5),
            ),
        ])
        db.session.commit()
        yield app
        db.session.remove()
        db.drop_all()


def test_least_attendance_lists_all_students_tied_at_minimum(attendance_app):
    with attendance_app.app_context():
        answer = answer_attendance_question(
            "least attendence record of grade 11",
            "11th",
        )

    assert "grade 11th: 0 all-time attendance entries" in answer
    assert "Low Count A (02)" in answer
    assert "Low Count B (03)" in answer
    assert "High Count (01)" not in answer
    assert "Other Grade (04)" not in answer


@pytest.mark.parametrize(
    "question",
    [
        "least attendance record",
        "lowest attendance",
        "fewest attendence records",
    ],
)
def test_least_attendance_questions_are_recognized(question):
    assert is_least_attendance_question(question)


def test_all_attendance_details_include_every_record_and_no_record_students(attendance_app):
    with attendance_app.app_context():
        answer = answer_attendance_question(
            "give all attendence detail of grade 11",
            "11th",
        )

    assert "All-time attendance details for grade 11th (2 record(s))" in answer
    assert "High Count (01)" in answer
    assert "Low Count A (02)" in answer
    assert "Low Count B (03)" in answer
    assert "Other Grade (04)" not in answer
    assert "2026-12-15" in answer
    assert "2026-12-16" in answer
    assert "09:00:00" in answer and "09:05:00" in answer
    assert answer.count("Present") == 2


@pytest.mark.parametrize(
    "question",
    [
        "all attendance detail",
        "all attendence details",
        "complete attendance history",
        "attendance record of grade 11",
        "attendance records for class 5",
    ],
)
def test_all_attendance_detail_questions_are_recognized(question):
    assert is_all_attendance_details_question(question)


def test_grade_attendance_record_request_returns_full_history(attendance_app):
    with attendance_app.app_context():
        answer = answer_attendance_question(
            "attendance record of grade 11",
            "11th",
        )

    assert "All-time attendance details for grade 11th (2 record(s))" in answer
    assert "High Count (01)" in answer
    assert "2026-12-15" in answer
    assert "2026-12-16" in answer


@pytest.mark.parametrize("record_term", ["attendance record", "attendance records"])
def test_grade_attendance_record_with_date_returns_only_that_day(
    attendance_app,
    record_term,
):
    question = f"{record_term} of grade 11 according to 16th December 2026"
    assert not is_all_attendance_details_question(
        "attendance record of grade 11 according to 16th dec"
    )

    with attendance_app.app_context():
        answer = answer_attendance_question(question, "11th")

    assert "Attendance record for grade 11th on 2026-12-16 (4):" in answer
    assert "High Count (01) — Present" in answer
    assert "Low Count A (02) — Absent" in answer
    assert "2026-12-15" not in answer


@pytest.mark.parametrize(
    "question",
    [
        "Who are present on 16th December?",
        "Who were absent on 2026-12-16?",
        "Who is on leave on 16th December?",
        "Which students were present today?",
    ],
)
def test_live_attendance_questions_are_recognized(question):
    assert is_live_attendance_question(question)


@pytest.mark.parametrize(
    "question",
    [
        "Give attendance information for all grades",
        "Show students present across all classes",
    ],
)
def test_all_grade_attendance_questions_are_recognized(question):
    assert is_all_grades_attendance_question(question)
    assert is_live_attendance_question(question)


def test_grade_number_is_not_mistaken_for_a_student_roll_number(attendance_app):
    with attendance_app.app_context():
        answer = answer_attendance_question(
            "who is present on 16th december from grade 11",
            "11th",
        )

    assert "Present on 2026-12-16 (1)" in answer
    assert "High Count (01)" in answer
    assert "Naman Krishn Dhyani (11)" not in answer


def test_monthly_attendance_chart_data_matches_google_sheets_counts(attendance_app):
    with attendance_app.app_context():
        for student in Student.query.all():
            student.registered_on = datetime(2026, 12, 1)
        db.session.commit()
        leave_student = Student.query.filter_by(roll_number="02").first()
        db.session.add(Attendance(
            student_id=leave_student.id,
            date=date(2026, 12, 16),
            status="Leave",
        ))
        db.session.commit()

        chart_data = monthly_attendance_chart_data(
            "11th",
            today=date(2026, 12, 16),
        )
        all_grade_chart_data = monthly_attendance_chart_data(
            today=date(2026, 12, 16),
        )

    students_by_roll = {
        student["roll_number"]: student
        for student in chart_data["students"]
    }
    assert chart_data["period"] == "December 2026"
    assert students_by_roll["01"]["present"] == 2
    assert students_by_roll["01"]["absent"] == 10
    assert students_by_roll["02"]["present"] == 0
    assert students_by_roll["02"]["leave"] == 1
    assert students_by_roll["02"]["absent"] == 11
    assert "04" not in students_by_roll
    all_grade_students = {
        student["roll_number"]: student
        for student in all_grade_chart_data["students"]
    }
    assert all_grade_chart_data["grade"] is None
    assert all_grade_students["04"]["grade"] == "10th"


def test_pie_chart_requests_are_recognized_as_attendance_questions():
    question = "Make a pie chart for each student's attendance"

    assert is_attendance_chart_question(question)
    assert is_live_attendance_question(question)


def test_recognized_present_updates_a_teacher_manual_leave_mark(attendance_app):
    with attendance_app.app_context():
        student = Student.query.filter_by(roll_number="02").first()
        leave_record = Attendance(
            student_id=student.id,
            date=datetime.now().date(),
            time=None,
            status="Leave",
            verification_method="Teacher Manual",
        )
        db.session.add(leave_record)
        db.session.flush()
        sync_entry = AttendanceSheetSync(
            attendance_id=leave_record.id,
            synced_at=datetime.now(),
        )
        db.session.add(sync_entry)
        db.session.commit()

        marked, message = AttendanceManager.mark_attendance(
            student.roll_number,
            identifier="roll",
            verification_method="Face Recognition",
        )

        db.session.refresh(leave_record)
        db.session.refresh(sync_entry)

    assert marked
    assert "manual status was updated" in message
    assert leave_record.status == "Present"
    assert leave_record.verification_method == "Face Recognition"
    assert sync_entry.synced_at is None
