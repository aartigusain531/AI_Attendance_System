from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy import column

import assistant.attendance_assistant as attendance_assistant


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("How many students are present in class 5?", (True, "5th")),
        ("Count absent students in Grade 11", (True, "11th")),
        ("Who is present in UKG?", (True, "UKG")),
        ("Who is present today?", (False, None)),
        ("How many are present in class 13?", (True, None)),
    ],
)
def test_parse_requested_grade(question, expected):
    assert attendance_assistant.parse_requested_grade(question) == expected


def test_present_count_question_is_live_attendance_question():
    assert attendance_assistant.is_live_attendance_question(
        "How many students are present in class 5 today?"
    )


def test_answer_attendance_question_counts_present_students(monkeypatch):
    students = [
        SimpleNamespace(
            id=1,
            name="Alex One",
            roll_number="1",
            department="",
            year="5th",
        ),
        SimpleNamespace(
            id=2,
            name="Alex Two",
            roll_number="2",
            department="",
            year="5th",
        ),
    ]
    student_query = MagicMock()
    student_query.filter_by.return_value.order_by.return_value.all.return_value = students
    attendance_query = MagicMock()
    attendance_query.filter.return_value.all.return_value = [
        SimpleNamespace(student_id=1, status="Present", time=None),
    ]
    monkeypatch.setattr(
        attendance_assistant,
        "Student",
        SimpleNamespace(query=student_query, roll_number=column("roll_number")),
    )
    monkeypatch.setattr(
        attendance_assistant,
        "Attendance",
        SimpleNamespace(
            query=attendance_query,
            student_id=column("student_id"),
            date=column("date"),
        ),
    )

    answer = attendance_assistant.answer_attendance_question(
        "How many students are present in class 5 today?",
        "5th",
    )

    today = datetime.utcnow().date()
    assert answer == f"1 student is marked Present in grade 5th on {today}."
