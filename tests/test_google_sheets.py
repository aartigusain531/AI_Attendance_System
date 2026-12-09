from datetime import date, time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from integrations.google_sheets import (
    HEADERS,
    GoogleSheetsSyncError,
    sync_attendance_rows,
)


def _record(record_id):
    student = SimpleNamespace(
        year="11th",
        roll_number=f"R{record_id}",
        name=f"Student {record_id}",
    )
    return SimpleNamespace(
        id=record_id,
        student=student,
        date=date(2026, 12, 8),
        time=time(9, 5, 6),
        status="Present",
        verification_method="Face + Voice",
    )


def _service(existing_values):
    service = MagicMock()
    service.spreadsheets().get.return_value.execute.return_value = {
        "sheets": [{"properties": {"sheetId": 0, "title": "Class 'A'"}}],
    }
    service.spreadsheets().values().get.return_value.execute.return_value = {
        "values": existing_values,
    }
    return service


def test_sync_initializes_empty_tab_and_appends_rows():
    service = _service([])

    count = sync_attendance_rows(service, "spreadsheet-id", 0, [_record(23)])

    values = service.spreadsheets().values()
    values.update.assert_called_once_with(
        spreadsheetId="spreadsheet-id",
        range="'Class ''A'''!A1:H1",
        valueInputOption="RAW",
        body={"values": [HEADERS]},
    )
    values.append.assert_called_once_with(
        spreadsheetId="spreadsheet-id",
        range="'Class ''A'''!A:H",
        valueInputOption="RAW",
        insertDataOption="INSERT_ROWS",
        body={
            "values": [[
                "23", "11th", "2026-12-08", "09:05:06", "R23",
                "Student 23", "Present", "Face + Voice",
            ]],
        },
    )
    assert count == 1


def test_sync_skips_record_ids_already_in_sheet():
    service = _service([HEADERS, ["23"]])

    count = sync_attendance_rows(service, "spreadsheet-id", 0, [_record(23), _record(24)])

    service.spreadsheets().values().append.assert_called_once()
    assert count == 1


def test_sync_rejects_a_nonempty_tab_with_different_headers():
    service = _service([["Existing data"]])

    with pytest.raises(GoogleSheetsSyncError, match="expected attendance headers"):
        sync_attendance_rows(service, "spreadsheet-id", 0, [_record(23)])

    service.spreadsheets().values().append.assert_not_called()
