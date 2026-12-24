from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy import column

import assistant.attendance_assistant as attendance_assistant
from models.database import student_roll_number_key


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


@pytest.mark.parametrize(
    "question",
    [
        "How many student were on leave on 22 December?",
        "How many students were on leave on 22 December?",
    ],
)
def test_leave_count_questions_are_live_attendance_questions(question):
    assert attendance_assistant.is_live_attendance_question(question)


@pytest.mark.parametrize(
    "question",
    [
        "name of student",
        "names of students",
        "student names",
        "who are the students?",
        "name those students",
        "names of those students",
    ],
)
def test_student_name_questions_are_live_attendance_questions(question):
    assert attendance_assistant.is_live_attendance_question(question)


def test_student_name_question_lists_registered_students(monkeypatch):
    student = SimpleNamespace(
        id=1,
        name="Alex One",
        roll_number="16",
        year="11th",
    )
    student_query = MagicMock()
    student_query.filter_by.return_value.all.return_value = [student]
    attendance_query = MagicMock()
    attendance_query.filter.return_value.all.return_value = []
    monkeypatch.setattr(
        attendance_assistant,
        "Student",
        SimpleNamespace(query=student_query),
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
        "name of student",
        "11th",
    )

    assert "Alex One (16)" in answer


def test_singular_student_leave_count_returns_the_requested_date_count(monkeypatch):
    students = [
        SimpleNamespace(id=1, name="Alex One", roll_number="1", year="11th"),
        SimpleNamespace(id=2, name="Alex Two", roll_number="2", year="11th"),
    ]
    student_query = MagicMock()
    student_query.filter_by.return_value.all.return_value = students
    attendance_query = MagicMock()
    attendance_query.filter.return_value.all.return_value = [
        SimpleNamespace(student_id=1, status="Leave", time=None),
        SimpleNamespace(student_id=2, status="Present", time=None),
    ]
    monkeypatch.setattr(
        attendance_assistant,
        "Student",
        SimpleNamespace(query=student_query),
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
        "How many student were on leave on 22 December 2026?",
        "11th",
    )

    assert answer == "1 student is marked Leave in grade 11th on 2026-12-22."


def test_student_roll_number_sort_key_sorts_numeric_values():
    students = [
        SimpleNamespace(roll_number="10"),
        SimpleNamespace(roll_number="2"),
        SimpleNamespace(roll_number="08"),
        SimpleNamespace(roll_number="A1"),
    ]

    assert [
        student.roll_number
        for student in sorted(students, key=student_roll_number_key)
    ] == ["2", "08", "10", "A1"]


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("present on 16th December 2026", datetime(2026, 12, 16).date()),
        ("present on December 16, 2026", datetime(2026, 12, 16).date()),
        ("present on 16 December", date(datetime.utcnow().year, 12, 16)),
        ("present on 16/12/2026", datetime(2026, 12, 16).date()),
        ("present on 2026-12-16", datetime(2026, 12, 16).date()),
        ("present today", None),
    ],
)
def test_parse_requested_date(question, expected):
    assert attendance_assistant.parse_requested_date(question) == expected


@pytest.mark.parametrize(
    ("question", "expected_date"),
    [
        ("How many students are present in class 5 today?", None),
        (
            "How many students are present in class 5 on 16th December 2026?",
            datetime(2026, 12, 16).date(),
        ),
    ],
)
def test_answer_attendance_question_counts_present_students(
    monkeypatch, question, expected_date
):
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
    student_query.filter_by.return_value.all.return_value = students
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
        question,
        "5th",
    )

    expected_date = expected_date or datetime.utcnow().date()
    assert answer == f"1 student is marked Present in grade 5th on {expected_date}."
    date_filter = attendance_query.filter.call_args.args[1]
    assert date_filter.right.value == expected_date


def test_answer_attendance_question_understands_natural_present_list(monkeypatch):
    student = SimpleNamespace(
        id=1,
        name="sanu",
        roll_number="16",
        department="AI",
        year="11th",
    )
    student_query = MagicMock()
    student_query.filter_by.return_value.all.return_value = [student]
    attendance_query = MagicMock()
    attendance_query.filter.return_value.all.return_value = [
        SimpleNamespace(
            student_id=1,
            status="Present",
            time=None,
        ),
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

    question = "who were present on 16 december 2026"
    answer = attendance_assistant.answer_attendance_question(question, "11th")

    assert answer == "Present on 2026-12-16 (1):\nsanu (16) — Present"
    date_filter = attendance_query.filter.call_args.args[1]
    assert date_filter.right.value == date(2026, 12, 16)


def test_answer_attendance_question_can_read_all_grades(monkeypatch):
    students = [
        SimpleNamespace(
            id=1,
            name="Alex One",
            roll_number="10",
            department="AI",
            year="5th",
        ),
        SimpleNamespace(
            id=2,
            name="Alex Two",
            roll_number="2",
            department="AI",
            year="11th",
        ),
    ]
    student_query = MagicMock()
    student_query.all.return_value = students
    attendance_query = MagicMock()
    attendance_query.filter.return_value.all.return_value = [
        SimpleNamespace(student_id=2, status="Present", time=None),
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
        "Who were present or absent in all grades on 2026-12-16?",
        None,
    )

    assert answer == (
        "Attendance on 2026-12-16 in all grades:\n"
        "Present (1):\n"
        "Alex Two (2), grade 11th — Present\n"
        "Absent (1):\n"
        "Alex One (10), grade 5th — Absent"
    )


def test_answer_attendance_question_handles_multiple_roll_numbers(monkeypatch):
    students = [
        SimpleNamespace(
            id=1, name="Piyush", roll_number="12", department="AI", year="11th"
        ),
        SimpleNamespace(
            id=2, name="Ansh", roll_number="7", department="AI", year="11th"
        ),
        SimpleNamespace(
            id=3, name="Prince", roll_number="13", department="AI", year="11th"
        ),
    ]
    student_query = MagicMock()
    student_query.filter_by.return_value.all.return_value = students
    attendance_query = MagicMock()
    attendance_query.filter.return_value.all.return_value = [
        SimpleNamespace(student_id=student.id, status="Present", time=None)
        for student in students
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
        "is roll no 12 13 and 7 present on 16th december 2026",
        "11th",
    )

    assert answer == (
        "Requested roll numbers in grade 11th on 2026-12-16:\n"
        "Ansh (7) — Present\n"
        "Piyush (12) — Present\n"
        "Prince (13) — Present"
    )
