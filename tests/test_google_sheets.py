from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

from integrations.google_sheets import (
    _ensure_month_worksheet,
    _monthly_headers,
    _write_monthly_values,
    build_monthly_attendance_values,
)


def test_monthly_table_marks_weekdays_and_calculates_totals():
    students = [
        SimpleNamespace(
            id=1,
            name="Student One",
            registered_on=datetime(2026, 3, 4),
        ),
        SimpleNamespace(
            id=2,
            name="Student Two",
            registered_on=datetime(2026, 3, 9),
        ),
    ]
    attendances = [
        SimpleNamespace(
            student_id=1,
            date=date(2026, 3, 4),
            status="Present",
        ),
        SimpleNamespace(
            student_id=1,
            date=date(2026, 3, 10),
            status="Present",
        ),
    ]

    values = build_monthly_attendance_values(
        students,
        attendances,
        2026,
        3,
        today=date(2026, 3, 10),
    )

    assert values[0] == [
        "S. No.",
        "Student Name",
        *(str(day) for day in range(1, 32)),
        "Total day Present",
        "Total day Absent",
    ]
    first_student = values[1]
    assert first_student[2:12] == ["", "", "", "P", "A", "A", "", "", "A", "P"]
    assert first_student[-2:] == [2, 3]
    second_student = values[2]
    assert second_student[2:12] == ["", "", "", "", "", "", "", "", "A", ""]
    assert second_student[-2:] == [0, 1]


def test_month_headers_follow_month_length():
    assert _monthly_headers(2026, 2) == [
        "S. No.",
        "Student Name",
        *(str(day) for day in range(1, 29)),
        "Total day Present",
        "Total day Absent",
    ]


def test_month_sheet_is_created_and_table_replaces_previous_cells():
    service = MagicMock()
    service.spreadsheets().get.return_value.execute.return_value = {
        "sheets": [{"properties": {"sheetId": 0, "title": "Sheet1"}}],
    }
    headers = _monthly_headers(2000, 1)

    title = _ensure_month_worksheet(
        service,
        "spreadsheet-id",
        0,
        2000,
        1,
        headers,
    )
    values = [headers, [1, "Student", *("" for _ in range(31)), 0, 0]]
    _write_monthly_values(service, "spreadsheet-id", title, values)

    service.spreadsheets().batchUpdate.assert_called_once()
    values_api = service.spreadsheets().values()
    values_api.clear.assert_called_once_with(
        spreadsheetId="spreadsheet-id",
        range="'January 2000'!A:AZ",
    )
    values_api.update.assert_called_once_with(
        spreadsheetId="spreadsheet-id",
        range="'January 2000'!A1",
        valueInputOption="RAW",
        body={"values": values},
    )
