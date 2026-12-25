import pytest

from assistant.system_assistant import (
    answer_system_question,
    is_teacher_count_question,
    is_teacher_list_question,
)


@pytest.mark.parametrize(
    "question",
    [
        "How many teacher are there?",
        "How many teachers are there?",
        "What is the total number of teachers?",
        "Teacher count",
    ],
)
def test_teacher_count_questions_are_recognized(question):
    assert is_teacher_count_question(question)


@pytest.mark.parametrize(
    "question",
    [
        "How do teachers log in?",
        "What grades can teachers access?",
    ],
)
def test_general_teacher_questions_are_not_teacher_count_questions(question):
    assert not is_teacher_count_question(question)


@pytest.mark.parametrize(
    "question",
    [
        "Can you give me teacher name?",
        "Show teacher names",
        "Who are the teachers?",
        "Teacher details",
    ],
)
def test_teacher_name_and_detail_questions_are_recognized(question):
    assert is_teacher_list_question(question)


def test_general_teacher_access_question_is_not_a_teacher_list_question():
    assert not is_teacher_list_question("How do teachers log in?")


def test_system_assistant_understands_common_spelling_errors():
    answer = answer_system_question("How can I take attendace?")

    assert "Start Attendance" in answer


def test_teacher_question_matching_tolerates_a_spelling_error():
    assert is_teacher_count_question("How many techer accounts are there?")
