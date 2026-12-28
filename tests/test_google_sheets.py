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
            roll_number="1",
            registered_on=datetime(2026, 3, 4),
        ),
        SimpleNamespace(
            id=2,
            name="Student Two",
            roll_number="2",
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
        SimpleNamespace(
            student_id=1,
            date=date(2026, 3, 5),
            status="Leave",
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
        "Roll Number",
        "Student Name",
        *(
            "Sunday" if date(2026, 3, day).weekday() == 6 else str(day)
            for day in range(1, 32)
        ),
        "Total day Present",
        "Total day Leave",
        "Total day Absent",
    ]
    first_student = values[1]
    assert first_student[:2] == ["1", "Student One"]
    assert first_student[2:12] == ["", "", "", "P", "L", "A", "", "A", "A", "P"]
    assert first_student[-3:] == [2, 1, 3]
    second_student = values[2]
    assert second_student[:2] == ["2", "Student Two"]
    assert second_student[2:12] == ["", "", "", "", "", "", "", "", "A", "A"]
    assert second_student[-3:] == [0, 0, 2]


def test_monthly_table_lists_students_in_roll_number_order():
    students = [
        SimpleNamespace(id=1, name="Ten", roll_number="10", registered_on=None),
        SimpleNamespace(id=2, name="Two", roll_number="2", registered_on=None),
        SimpleNamespace(id=3, name="Eight", roll_number="08", registered_on=None),
        SimpleNamespace(id=4, name="Alpha", roll_number="A1", registered_on=None),
    ]

    values = build_monthly_attendance_values(
        students,
        [],
        2026,
        3,
        today=date(2026, 3, 10),
    )

    assert [row[0] for row in values[1:]] == ["2", "08", "10", "A1"]


def test_month_headers_follow_month_length():
    assert _monthly_headers(2026, 2) == [
        "Roll Number",
        "Student Name",
        *(
            "Sunday" if date(2026, 2, day).weekday() == 6 else str(day)
            for day in range(1, 29)
        ),
        "Total day Present",
        "Total day Leave",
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
    values = [headers, [1, "Student", *("" for _ in range(31)), 0, 0, 0]]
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


def test_month_table_formats_header_present_and_absent_cells():
    service = MagicMock()
    service.spreadsheets().get.return_value.execute.return_value = {
        "sheets": [{"properties": {"sheetId": 7, "title": "January 2000"}}],
    }
    headers = _monthly_headers(2000, 1)
    values = [
        headers,
        [1, "Student", "P", "A", *("" for _ in range(27)), 1, 0, 1],
    ]

    _write_monthly_values(service, "spreadsheet-id", "January 2000", values)

    batch_call = service.spreadsheets().batchUpdate.call_args
    requests = batch_call.kwargs["body"]["requests"]
    header_format = next(
        request["repeatCell"]
        for request in requests
        if "repeatCell" in request
        and request["repeatCell"]["range"]["startRowIndex"] == 0
    )
    assert header_format["cell"]["userEnteredFormat"]["backgroundColor"] == {
        "red": 41 / 255,
        "green": 79 / 255,
        "blue": 57 / 255,
    }
    sunday_header_formats = [
        request["repeatCell"]
        for request in requests
        if "repeatCell" in request
        and request["repeatCell"]["cell"].get("userEnteredFormat", {}).get(
            "textRotation"
        )
    ]
    assert [
        formatting["range"]["startColumnIndex"]
        for formatting in sunday_header_formats
    ] == [3, 10, 17, 24, 31]
    assert all(
        formatting["cell"]["userEnteredFormat"]["textRotation"] == {
            "angle": 0,
        }
        for formatting in sunday_header_formats
    )

    conditional_rules = [
        request["addConditionalFormatRule"]["rule"]
        for request in requests
        if "addConditionalFormatRule" in request
    ]
    assert len(conditional_rules) == 3
    assert conditional_rules[0]["booleanRule"]["condition"]["values"][0]["userEnteredValue"] == "P"
    assert conditional_rules[1]["booleanRule"]["condition"]["values"][0]["userEnteredValue"] == "A"
    assert conditional_rules[2]["booleanRule"]["condition"]["values"][0]["userEnteredValue"] == "L"


def test_month_table_counts_explicit_weekend_absence():
    student = SimpleNamespace(
        id=1,
        name="Student One",
        roll_number="1",
        registered_on=datetime(2026, 3, 1),
    )
    attendances = [
        SimpleNamespace(
            student_id=1,
            date=date(2026, 3, 7),
            status="Absent",
        ),
        SimpleNamespace(
            student_id=1,
            date=date(2026, 3, 8),
            status="Leave",
        ),
    ]

    values = build_monthly_attendance_values(
        [student],
        attendances,
        2026,
        3,
        today=date(2026, 3, 10),
    )

    row = values[1]
    assert row[2 + 6] == "A"
    assert row[2 + 7] == "L"
    assert row[2] == "A"
    assert row[-3:] == [0, 1, 9]
