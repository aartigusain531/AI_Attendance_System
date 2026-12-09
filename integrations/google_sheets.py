"""Google Sheets synchronization for attendance records."""

from datetime import datetime, timezone

import config
from sqlalchemy import select

from models.database import Attendance, AttendanceSheetSync, db


HEADERS = [
    "Attendance Record ID",
    "Class",
    "Date",
    "Time",
    "Roll Number",
    "Student Name",
    "Status",
    "Verification Method",
]


class GoogleSheetsSyncError(RuntimeError):
    """Raised when attendance cannot be synchronized with Google Sheets."""


def _settings():
    credentials_file = config.GOOGLE_SHEETS_CREDENTIALS_FILE
    spreadsheet_id = config.GOOGLE_SHEETS_SPREADSHEET_ID
    if not credentials_file and not spreadsheet_id:
        return None
    if not credentials_file or not spreadsheet_id:
        raise GoogleSheetsSyncError(
            "Set both GOOGLE_SHEETS_CREDENTIALS_FILE and "
            "GOOGLE_SHEETS_SPREADSHEET_ID."
        )
    try:
        gid = int(config.GOOGLE_SHEETS_GID)
    except ValueError as error:
        raise GoogleSheetsSyncError("GOOGLE_SHEETS_GID must be an integer.") from error
    return credentials_file, spreadsheet_id, gid


def _build_service(credentials_file):
    try:
        from google.auth.exceptions import GoogleAuthError
        from google.oauth2.service_account import Credentials
        from googleapiclient.discovery import build
        from googleapiclient.errors import HttpError
    except ImportError as error:
        raise GoogleSheetsSyncError(
            "Install the Google Sheets dependencies from requirements.txt."
        ) from error

    try:
        credentials = Credentials.from_service_account_file(
            credentials_file,
            scopes=["https://www.googleapis.com/auth/spreadsheets"],
        )
        return build("sheets", "v4", credentials=credentials, cache_discovery=False)
    except (GoogleAuthError, HttpError, OSError, ValueError) as error:
        raise GoogleSheetsSyncError(
            f"Could not authenticate with the configured service account: {error}"
        ) from error


def _record_row(record):
    student = record.student
    if student is None:
        raise GoogleSheetsSyncError(
            f"Attendance record {record.id} has no associated student."
        )
    return [
        str(record.id),
        student.year or "",
        record.date.isoformat(),
        record.time.isoformat(timespec="seconds"),
        student.roll_number,
        student.name,
        record.status or "",
        record.verification_method or "",
    ]


def _worksheet_title(service, spreadsheet_id, gid):
    from googleapiclient.errors import HttpError

    try:
        metadata = service.spreadsheets().get(
            spreadsheetId=spreadsheet_id,
            fields="sheets(properties(sheetId,title))",
        ).execute()
    except HttpError as error:
        raise GoogleSheetsSyncError(
            f"Could not read the spreadsheet metadata: {error}"
        ) from error

    for sheet in metadata.get("sheets", []):
        properties = sheet.get("properties", {})
        if properties.get("sheetId") == gid:
            return properties["title"]
    raise GoogleSheetsSyncError(f"No worksheet tab has gid={gid}.")


def sync_attendance_rows(service, spreadsheet_id, gid, records):
    """Write records not already present, identified by their local record ID."""
    from googleapiclient.errors import HttpError

    title = _worksheet_title(service, spreadsheet_id, gid)
    quoted_title = "'" + title.replace("'", "''") + "'"
    values_api = service.spreadsheets().values()
    try:
        result = values_api.get(
            spreadsheetId=spreadsheet_id,
            range=f"{quoted_title}!A:H",
        ).execute()
        values = result.get("values", [])

        if not values:
            values_api.update(
                spreadsheetId=spreadsheet_id,
                range=f"{quoted_title}!A1:H1",
                valueInputOption="RAW",
                body={"values": [HEADERS]},
            ).execute()
            existing_ids = set()
        else:
            if values[0] != HEADERS:
                raise GoogleSheetsSyncError(
                    "The selected worksheet must be empty or have the expected "
                    "attendance headers in row 1."
                )
            existing_ids = {
                row[0] for row in values[1:] if row and row[0]
            }

        new_rows = [
            _record_row(record)
            for record in records
            if str(record.id) not in existing_ids
        ]
        if new_rows:
            values_api.append(
                spreadsheetId=spreadsheet_id,
                range=f"{quoted_title}!A:H",
                valueInputOption="RAW",
                insertDataOption="INSERT_ROWS",
                body={"values": new_rows},
            ).execute()
        return len(new_rows)
    except HttpError as error:
        raise GoogleSheetsSyncError(
            f"Google Sheets rejected the attendance update: {error}"
        ) from error


def enqueue_existing_attendance():
    settings = _settings()
    if settings is None:
        return

    known_ids = select(AttendanceSheetSync.attendance_id)
    missing = Attendance.query.filter(~Attendance.id.in_(known_ids)).all()
    if missing:
        db.session.add_all(
            AttendanceSheetSync(attendance_id=record.id) for record in missing
        )
        db.session.commit()


def sync_pending_attendance():
    settings = _settings()
    if settings is None:
        return 0

    pending = (
        AttendanceSheetSync.query.filter(AttendanceSheetSync.synced_at.is_(None))
        .join(Attendance)
        .order_by(Attendance.id)
        .all()
    )
    if not pending:
        return 0

    credentials_file, spreadsheet_id, gid = settings
    service = _build_service(credentials_file)
    synced_count = sync_attendance_rows(
        service,
        spreadsheet_id,
        gid,
        [entry.attendance for entry in pending],
    )
    for entry in pending:
        entry.synced_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.session.commit()
    return synced_count
