"""Google Sheets synchronization for attendance records."""

import calendar
from datetime import date, datetime, timedelta, timezone
import threading

import config
from sqlalchemy import or_, select
from sqlalchemy.exc import SQLAlchemyError

from models.database import (
    Attendance,
    AttendanceSheetSync,
    Student,
    db,
    student_roll_number_key,
)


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


def _spreadsheet_sheets(service, spreadsheet_id):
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
    return [
        sheet.get("properties", {})
        for sheet in metadata.get("sheets", [])
    ]


def _monthly_headers(year, month):
    month_days = calendar.monthrange(year, month)[1]
    return [
        "Roll Number",
        "Student Name",
        *(
            "Sunday" if date(year, month, day).weekday() == 6 else str(day)
            for day in range(1, month_days + 1)
        ),
        "Total day Present",
        "Total day Leave",
        "Total day Absent",
    ]


def build_monthly_attendance_values(students, attendances, year, month, today=None):
    """Build the monthly student-by-date attendance table for Google Sheets."""
    today = today or date.today()
    month_start = date(year, month, 1)
    month_end = date(year, month, calendar.monthrange(year, month)[1])
    headers = _monthly_headers(year, month)
    present_dates = {}
    leave_dates = {}
    absent_dates = {}
    for record in attendances:
        if (record.date.year, record.date.month) != (year, month):
            continue
        status = (record.status or "Present").casefold()
        if status == "present":
            present_dates.setdefault(record.student_id, set()).add(record.date)
        elif status == "leave":
            leave_dates.setdefault(record.student_id, set()).add(record.date)
        elif status == "absent":
            absent_dates.setdefault(record.student_id, set()).add(record.date)

    last_absence_day = min(month_end, today)
    values = [headers]
    for student in sorted(students, key=student_roll_number_key):
        registration_date = (
            student.registered_on.date()
            if student.registered_on
            else month_start
        )
        active_start = max(month_start, registration_date)
        student_present_dates = present_dates.get(student.id, set())
        student_leave_dates = leave_dates.get(student.id, set())
        student_absent_dates = absent_dates.get(student.id, set())
        day_cells = []
        present_count = 0
        leave_count = 0
        absent_count = 0
        for day in range(1, month_end.day + 1):
            current_date = date(year, month, day)
            is_workday = current_date.weekday() != 5 or current_date == today
            is_present = current_date in student_present_dates
            is_leave = current_date in student_leave_dates
            if is_present and active_start <= current_date <= today:
                present_count += 1
            if is_leave and active_start <= current_date <= today:
                leave_count += 1

            if current_date < active_start or current_date > today:
                day_cells.append("")
            elif is_present:
                day_cells.append("P")
            elif is_leave:
                day_cells.append("L")
            elif current_date in student_absent_dates:
                day_cells.append("A")
            elif not is_workday:
                day_cells.append("")
            else:
                day_cells.append("A")

            is_explicit_absence = current_date in student_absent_dates
            is_inferred_absence = (
                is_workday
                and current_date <= last_absence_day
                and current_date not in student_present_dates
                and current_date not in student_leave_dates
            )
            if (
                active_start <= current_date <= today
                and (is_explicit_absence or is_inferred_absence)
            ):
                absent_count += 1

        values.append([
            student.roll_number,
            student.name,
            *day_cells,
            present_count,
            leave_count,
            absent_count,
        ])
    return values


def _ensure_month_worksheet(service, spreadsheet_id, gid, year, month, headers):
    from googleapiclient.errors import HttpError

    title = date(year, month, 1).strftime("%B %Y")
    sheets = _spreadsheet_sheets(service, spreadsheet_id)
    target_sheet = next((sheet for sheet in sheets if sheet.get("title") == title), None)
    if target_sheet:
        return title

    selected_sheet = next(
        (sheet for sheet in sheets if sheet.get("sheetId") == gid),
        None,
    )
    if selected_sheet and date.today().year == year and date.today().month == month:
        selected_title = selected_sheet.get("title", "")
        quoted_selected_title = "'" + selected_title.replace("'", "''") + "'"
        values = service.spreadsheets().values().get(
            spreadsheetId=spreadsheet_id,
            range=f"{quoted_selected_title}!A1:AZ1000",
        ).execute().get("values", [])
        if len(values) <= 1:
            try:
                service.spreadsheets().batchUpdate(
                    spreadsheetId=spreadsheet_id,
                    body={"requests": [{
                        "updateSheetProperties": {
                            "properties": {
                                "sheetId": gid,
                                "title": title,
                            },
                            "fields": "title",
                        }
                    }]},
                ).execute()
            except HttpError as error:
                raise GoogleSheetsSyncError(
                    f"Could not name the monthly worksheet '{title}': {error}"
                ) from error
            return title

    try:
        service.spreadsheets().batchUpdate(
            spreadsheetId=spreadsheet_id,
            body={"requests": [{
                "addSheet": {
                    "properties": {
                        "title": title,
                        "gridProperties": {
                            "rowCount": max(1000, len(headers) + 1),
                            "columnCount": len(headers),
                        },
                    }
                }
            }]},
        ).execute()
    except HttpError as error:
        raise GoogleSheetsSyncError(
            f"Could not create the monthly worksheet '{title}': {error}"
        ) from error
    return title


def _write_monthly_values(service, spreadsheet_id, title, values):
    from googleapiclient.errors import HttpError

    quoted_title = "'" + title.replace("'", "''") + "'"
    values_api = service.spreadsheets().values()
    try:
        values_api.clear(
            spreadsheetId=spreadsheet_id,
            range=f"{quoted_title}!A:AZ",
        ).execute()
        values_api.update(
            spreadsheetId=spreadsheet_id,
            range=f"{quoted_title}!A1",
            valueInputOption="RAW",
            body={"values": values},
        ).execute()

        sheet_id = None
        for sheet in _spreadsheet_sheets(service, spreadsheet_id):
            if sheet.get("title") == title:
                sheet_id = sheet.get("sheetId")
                break

        if sheet_id is not None:
            column_count = len(values[0]) if values else 0
            row_count = len(values)
            day_start_column = 2
            day_end_column = max(day_start_column, column_count - 3)
            requests = [
                {
                    "repeatCell": {
                        "range": {
                            "sheetId": sheet_id,
                            "startRowIndex": 0,
                            "endRowIndex": 1,
                            "startColumnIndex": 0,
                            "endColumnIndex": column_count,
                        },
                        "cell": {
                            "userEnteredFormat": {
                                "backgroundColor": {
                                    "red": 41 / 255,
                                    "green": 79 / 255,
                                    "blue": 57 / 255,
                                },
                                "horizontalAlignment": "CENTER",
                                "textFormat": {
                                    "foregroundColor": {
                                        "red": 1,
                                        "green": 1,
                                        "blue": 1,
                                    },
                                    "bold": True,
                                },
                            }
                        },
                        "fields": "userEnteredFormat(backgroundColor,horizontalAlignment,textFormat)",
                    }
                },
                {
                    "repeatCell": {
                        "range": {
                            "sheetId": sheet_id,
                            "startRowIndex": 1,
                            "endRowIndex": row_count,
                            "startColumnIndex": 0,
                            "endColumnIndex": column_count,
                        },
                        "cell": {
                            "userEnteredFormat": {
                                "horizontalAlignment": "CENTER",
                            }
                        },
                        "fields": "userEnteredFormat.horizontalAlignment",
                    }
                },
                {
                    "addConditionalFormatRule": {
                        "rule": {
                            "ranges": [{
                                "sheetId": sheet_id,
                                "startRowIndex": 1,
                                "endRowIndex": row_count,
                                "startColumnIndex": day_start_column,
                                "endColumnIndex": day_end_column,
                            }],
                            "booleanRule": {
                                "condition": {
                                    "type": "TEXT_EQ",
                                    "values": [{"userEnteredValue": "P"}],
                                },
                                "format": {
                                    "backgroundColor": {
                                        "red": 231 / 255,
                                        "green": 240 / 255,
                                        "blue": 229 / 255,
                                    },
                                    "textFormat": {
                                        "foregroundColor": {
                                            "red": 53 / 255,
                                            "green": 102 / 255,
                                            "blue": 74 / 255,
                                        },
                                        "bold": True,
                                    },
                                },
                            },
                        },
                        "index": 0,
                    }
                },
                {
                    "addConditionalFormatRule": {
                        "rule": {
                            "ranges": [{
                                "sheetId": sheet_id,
                                "startRowIndex": 1,
                                "endRowIndex": row_count,
                                "startColumnIndex": day_start_column,
                                "endColumnIndex": day_end_column,
                            }],
                            "booleanRule": {
                                "condition": {
                                    "type": "TEXT_EQ",
                                    "values": [{"userEnteredValue": "A"}],
                                },
                                "format": {
                                    "backgroundColor": {
                                        "red": 1,
                                        "green": 242 / 255,
                                        "blue": 242 / 255,
                                    },
                                    "textFormat": {
                                        "foregroundColor": {
                                            "red": 156 / 255,
                                            "green": 52 / 255,
                                            "blue": 52 / 255,
                                        },
                                        "bold": True,
                                    },
                                },
                            },
                        },
                        "index": 1,
                    }
                },
                {
                    "addConditionalFormatRule": {
                        "rule": {
                            "ranges": [{
                                "sheetId": sheet_id,
                                "startRowIndex": 1,
                                "endRowIndex": row_count,
                                "startColumnIndex": day_start_column,
                                "endColumnIndex": day_end_column,
                            }],
                            "booleanRule": {
                                "condition": {
                                    "type": "TEXT_EQ",
                                    "values": [{"userEnteredValue": "L"}],
                                },
                                "format": {
                                    "backgroundColor": {
                                        "red": 1,
                                        "green": 245 / 255,
                                        "blue": 204 / 255,
                                    },
                                    "textFormat": {
                                        "foregroundColor": {
                                            "red": 133 / 255,
                                            "green": 77 / 255,
                                            "blue": 14 / 255,
                                        },
                                        "bold": True,
                                    },
                                },
                            },
                        },
                        "index": 2,
                    }
                },
                {
                    "updateSheetProperties": {
                        "properties": {
                            "sheetId": sheet_id,
                            "gridProperties": {
                                "frozenRowCount": 1,
                            },
                        },
                        "fields": "gridProperties.frozenRowCount",
                    }
                },
            ]
            for column_index, header in enumerate(
                values[0][day_start_column:day_end_column],
                start=day_start_column,
            ):
                if header == "Sunday":
                    requests.append({
                        "repeatCell": {
                            "range": {
                                "sheetId": sheet_id,
                                "startRowIndex": 0,
                                "endRowIndex": 1,
                                "startColumnIndex": column_index,
                                "endColumnIndex": column_index + 1,
                            },
                            "cell": {
                                "userEnteredFormat": {
                                    "textRotation": {"angle": 0},
                                }
                            },
                            "fields": "userEnteredFormat.textRotation",
                        }
                    })
            service.spreadsheets().batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={"requests": requests},
            ).execute()
    except HttpError as error:
        raise GoogleSheetsSyncError(
            f"Google Sheets rejected the monthly attendance update: {error}"
        ) from error


def sync_attendance_month(
    service, spreadsheet_id, gid, year, month, include_recent=False
):
    """Rebuild one month tab from the current roster and eligible local records."""
    headers = _monthly_headers(year, month)
    title = _ensure_month_worksheet(
        service, spreadsheet_id, gid, year, month, headers
    )
    month_start = date(year, month, 1)
    month_end = date(year, month, calendar.monthrange(year, month)[1])
    students = Student.query.all()
    eligible_before = datetime.utcnow() - timedelta(
        seconds=config.GOOGLE_SHEETS_SYNC_INTERVAL_SECONDS
    )
    attendance_query = Attendance.query.filter(
        Attendance.date >= month_start,
        Attendance.date <= month_end,
    )
    if not include_recent:
        attendance_query = attendance_query.outerjoin(
            AttendanceSheetSync,
            AttendanceSheetSync.attendance_id == Attendance.id,
        ).filter(
            or_(
                Attendance.created_at <= eligible_before,
                AttendanceSheetSync.synced_at.is_not(None),
            )
        )
    attendances = attendance_query.order_by(Attendance.id).all()
    values = build_monthly_attendance_values(
        students, attendances, year, month
    )
    _write_monthly_values(service, spreadsheet_id, title, values)
    return len(students)


def upload_attendance_month(year, month):
    """Upload a month's attendance immediately, including recent records."""
    settings = _settings()
    if settings is None:
        raise GoogleSheetsSyncError(
            "Configure Google Sheets credentials and spreadsheet ID before uploading."
        )

    credentials_file, spreadsheet_id, gid = settings
    service = _build_service(credentials_file)
    enqueue_existing_attendance()
    month_start = date(year, month, 1)
    month_end = date(year, month, calendar.monthrange(year, month)[1])
    sync_entries = (
        AttendanceSheetSync.query.join(Attendance)
        .filter(Attendance.date >= month_start, Attendance.date <= month_end)
        .all()
    )
    sync_attendance_month(
        service,
        spreadsheet_id,
        gid,
        year,
        month,
        include_recent=True,
    )

    synced_at = datetime.now(timezone.utc).replace(tzinfo=None)
    for entry in sync_entries:
        entry.synced_at = synced_at
    db.session.commit()
    return len(sync_entries)


def sync_attendance_rows(service, spreadsheet_id, gid, records):
    """Rebuild monthly tabs affected by the supplied attendance records."""
    months = sorted({
        (record.date.year, record.date.month)
        for record in records
    })
    for year, month in months:
        sync_attendance_month(service, spreadsheet_id, gid, year, month)
    return len(records)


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

    eligible_before = datetime.utcnow() - timedelta(
        seconds=config.GOOGLE_SHEETS_SYNC_INTERVAL_SECONDS
    )
    pending = (
        AttendanceSheetSync.query.filter(AttendanceSheetSync.synced_at.is_(None))
        .join(Attendance)
        .filter(Attendance.created_at <= eligible_before)
        .order_by(Attendance.id)
        .all()
    )
    if not pending:
        return 0

    credentials_file, spreadsheet_id, gid = settings
    service = _build_service(credentials_file)
    sync_attendance_rows(
        service,
        spreadsheet_id,
        gid,
        [entry.attendance for entry in pending],
    )
    for entry in pending:
        entry.synced_at = datetime.now(timezone.utc).replace(tzinfo=None)
    db.session.commit()
    return len(pending)


def start_attendance_sync_scheduler(app, interval_seconds=None):
    """Start a background worker that syncs queued records after the delay."""
    interval_seconds = (
        config.GOOGLE_SHEETS_SYNC_INTERVAL_SECONDS
        if interval_seconds is None
        else interval_seconds
    )
    if interval_seconds <= 0:
        raise ValueError("The Google Sheets sync interval must be positive.")

    scheduler_key = "attendance_sheet_sync_thread"
    if scheduler_key in app.extensions:
        return app.extensions[scheduler_key]

    def run_scheduler():
        last_report_date = None
        while True:
            threading.Event().wait(min(interval_seconds, 60))
            today = date.today()
            with app.app_context():
                try:
                    enqueue_existing_attendance()
                    synced_count = sync_pending_attendance()
                    if last_report_date != today:
                        settings = _settings()
                        if settings is not None:
                            credentials_file, spreadsheet_id, gid = settings
                            sync_attendance_month(
                                _build_service(credentials_file),
                                spreadsheet_id,
                                gid,
                                today.year,
                                today.month,
                            )
                        last_report_date = today
                except (GoogleSheetsSyncError, SQLAlchemyError):
                    app.logger.exception(
                        "Google Sheets attendance sync failed; records remain queued."
                    )
                    continue
                if synced_count:
                    app.logger.info(
                        "Synced %s attendance record(s) to Google Sheets.",
                        synced_count,
                    )

    worker = threading.Thread(
        target=run_scheduler,
        name="google-sheets-attendance-sync",
        daemon=True,
    )
    app.extensions[scheduler_key] = worker
    worker.start()
    return worker
