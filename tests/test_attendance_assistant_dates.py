from datetime import date

import pytest

from assistant.attendance_assistant import _question_date


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Who is present on 16th December?", date(2026, 12, 16)),
        ("Who is absent on December 16th?", date(2026, 12, 16)),
        ("Who was present on 16 December 2025?", date(2025, 12, 16)),
        ("Who was present on 2026-12-16?", date(2026, 12, 16)),
    ],
)
def test_question_date_parses_natural_and_iso_dates(question, expected):
    target_date, _ = _question_date(question, date(2026, 12, 19))

    assert target_date == expected


def test_question_date_rejects_invalid_natural_dates():
    with pytest.raises(ValueError, match="valid date"):
        _question_date("Who was present on 31st February?", date(2026, 12, 19))
