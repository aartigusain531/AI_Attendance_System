import calendar
import re
from datetime import date, datetime, timedelta

from integrations.google_sheets import build_monthly_attendance_values
from models.database import Attendance, Student, student_roll_number_key
from sqlalchemy import func

_MONTH_NUMBERS = {}
for _month_number in range(1, 13):
    _MONTH_NUMBERS[calendar.month_name[_month_number].casefold()] = _month_number
    _MONTH_NUMBERS[calendar.month_abbr[_month_number].casefold()] = _month_number

_MONTH_PATTERN = "|".join(
    sorted((re.escape(month) for month in _MONTH_NUMBERS), key=len, reverse=True)
)
_QUESTION_DATE_PATTERNS = (
    (re.compile(r"\b\d{4}-\d{2}-\d{2}\b"), "iso"),
    (
        re.compile(
            rf"\b(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?"
            rf"(?P<month>{_MONTH_PATTERN})(?:,?\s+(?P<year>\d{{4}}))?\b",
            re.IGNORECASE,
        ),
        "natural",
    ),
    (
        re.compile(
            rf"\b(?P<month>{_MONTH_PATTERN})\s+"
            rf"(?P<day>\d{{1,2}})(?:st|nd|rd|th)?"
            rf"(?:,?\s+(?P<year>\d{{4}}))?\b",
            re.IGNORECASE,
        ),
        "natural",
    ),
)
_NON_NAME_TOKENS = {
    "all", "absent", "attendance", "class", "count", "grade", "history",
    "is", "least", "leave", "list", "lowest", "many", "present", "record", "records",
    "registered", "roll", "show",
    "student", "students", "status", "today", "total", "who", "yesterday",
}
_STUDENT_LIST_TERMS = (
    "all students", "list students", "student list", "show students",
    "student name", "name of student", "names of students",
    "names of the students", "name those students", "names of those students",
    "who are the students",
)

_LIVE_ATTENDANCE_TERMS = (
    "who is present", "who are present", "who was present", "who were present",
    "who is absent", "who are absent", "who was absent", "who were absent",
    "who is on leave", "who are on leave", "who was on leave", "who were on leave",
    "which students are present", "which students were present",
    "which students are absent", "which students were absent",
    "which students are on leave", "students on leave", "leave list",
    *_STUDENT_LIST_TERMS,
    "attendance history", "attendance records",
    "attendance record", "how many student", "is present", "are present",
    "is absent", "are absent", "roll number",
)
_ROLL_LIST_PATTERN = re.compile(
    r"\broll(?:\s+(?:numbers?|nos?\.?))?\s*(?:is|are|:)?\s*"
    r"(?P<rolls>\d+(?:(?:\s*(?:,|and|&)\s*|\s+)\d+)*)",
    re.IGNORECASE,
)

_MONTH_PATTERN = (
    r"january|february|march|april|may|june|july|august|september|"
    r"october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|"
    r"oct|nov|dec"
)
_REQUESTED_DATE_PATTERNS = (
    (re.compile(r"\b\d{4}-\d{2}-\d{2}\b"), "%Y-%m-%d"),
    (re.compile(r"\b\d{1,2}/\d{1,2}/\d{4}\b"), "%d/%m/%Y"),
)
_NATURAL_DATE_PATTERN = re.compile(
    rf"\b(?:(?P<day_first>\d{{1,2}})(?:st|nd|rd|th)?\s+"
    rf"(?P<month_first>{_MONTH_PATTERN})(?:\s+(?P<year_first>\d{{4}}))?|"
    rf"(?P<month_second>{_MONTH_PATTERN})\s+"
    rf"(?P<day_second>\d{{1,2}})(?:st|nd|rd|th)?"
    rf"(?:,?\s+(?P<year_second>\d{{4}}))?)\b",
    re.IGNORECASE,
)


def _question_date(question, today):
    for pattern, date_format in _QUESTION_DATE_PATTERNS:
        match = pattern.search(question)
        if not match:
            continue

        try:
            if date_format == "iso":
                target_date = datetime.strptime(match.group(), "%Y-%m-%d").date()
            else:
                target_date = datetime(
                    int(match.group("year") or today.year),
                    _MONTH_NUMBERS[match.group("month").casefold()],
                    int(match.group("day")),
                ).date()
        except ValueError as error:
            raise ValueError(
                "Please use a valid date, such as 16 December 2026 or 2026-12-16."
            ) from error

        return target_date, match

    if re.search(r"\byesterday\b", question, re.IGNORECASE):
        return today - timedelta(days=1), None
    return today, None


def is_least_attendance_question(question):
    return re.search(
        r"\b(?:least|lowest|fewest)\s+(?:attendance|attendence)\b",
        question,
        re.IGNORECASE,
    ) is not None


def _question_has_attendance_date(question):
    return (
        any(pattern.search(question) for pattern, _ in _REQUESTED_DATE_PATTERNS)
        or _NATURAL_DATE_PATTERN.search(question) is not None
        or re.search(r"\b(?:today|yesterday)\b", question, re.IGNORECASE) is not None
    )


def is_all_attendance_details_question(question):
    if is_least_attendance_question(question) or _question_has_attendance_date(question):
        return False

    asks_all_details = re.search(
        r"\b(?:all|full|complete)\s+(?:attendance|attendence)\s+"
        r"(?:details?|records?|history)\b",
        question,
        re.IGNORECASE,
    )
    asks_grade_details = re.search(
        r"\b(?:attendance|attendence)\s+(?:details?|records?|history)\s+"
        r"(?:of|for|in)\s+(?:all\s+)?(?:grades?|class(?:es)?)\b",
        question,
        re.IGNORECASE,
    )
    return asks_all_details is not None or asks_grade_details is not None


def is_attendance_chart_question(question):
    question_text = question.casefold()
    return (
        "pie chart" in question_text
        or (
            "chart" in question_text
            and any(term in question_text for term in ("attendance", "student", "present", "absent"))
        )
    )


def is_all_grades_attendance_question(question):
    question_text = question.casefold()
    asks_all_grades = re.search(
        r"\ball\s+(?:grades?|class(?:es)?)\b",
        question_text,
    )
    asks_attendance = re.search(
        r"\b(attendance|student|present|absent|leave)\b",
        question_text,
    )
    return bool(asks_all_grades and asks_attendance)


def monthly_attendance_chart_data(grade=None, today=None):
    today = today or date.today()
    month_start = date(today.year, today.month, 1)
    month_end = date(
        today.year,
        today.month,
        calendar.monthrange(today.year, today.month)[1],
    )
    student_query = Student.query
    if grade is not None:
        student_query = student_query.filter_by(year=grade)
    students = student_query.order_by(Student.name, Student.roll_number).all()
    student_ids = [student.id for student in students]
    attendances = (
        Attendance.query.filter(
            Attendance.student_id.in_(student_ids),
            Attendance.date >= month_start,
            Attendance.date <= month_end,
        ).all()
        if student_ids
        else []
    )
    monthly_values = build_monthly_attendance_values(
        students,
        attendances,
        today.year,
        today.month,
        today=today,
    )
    return {
        "period": today.strftime("%B %Y"),
        "grade": grade,
        "students": [
            {
                "name": student.name,
                "roll_number": student.roll_number,
                "grade": student.year,
                "present": row[-3],
                "leave": row[-2],
                "absent": row[-1],
            }
            for student, row in zip(students, monthly_values[1:])
        ],
    }


def is_live_attendance_question(question):
    question_text = question.casefold()
    return (
        is_all_attendance_details_question(question)
        or is_least_attendance_question(question)
        or is_attendance_chart_question(question)
        or is_all_grades_attendance_question(question)
        or any(term in question_text for term in _LIVE_ATTENDANCE_TERMS)
    )


def parse_requested_grade(question: str) -> tuple[bool, str | None]:
    match = re.search(
        r"\b(?:(?:grade|class)\s+|in\s+)"
        r"(LKG|UKG|\d{1,2}(?:st|nd|rd|th)?)\b",
        question,
        re.IGNORECASE,
    )
    if not match:
        return False, None

    raw_grade = match.group(1).casefold()
    if raw_grade in {"lkg", "ukg"}:
        return True, raw_grade.upper()

    number_match = re.match(r"\d+", raw_grade)
    grade_number = int(number_match.group())
    if not 1 <= grade_number <= 12:
        return True, None

    suffix = (
        "th" if 10 <= grade_number % 100 <= 20 else
        {1: "st", 2: "nd", 3: "rd"}.get(grade_number % 10, "th")
    )
    return True, f"{grade_number}{suffix}"


def parse_requested_date(question: str) -> date | None:
    for pattern, date_format in _REQUESTED_DATE_PATTERNS:
        match = pattern.search(question)
        if match:
            try:
                return datetime.strptime(match.group(), date_format).date()
            except ValueError as error:
                raise ValueError("Please use a valid date.") from error

    match = _NATURAL_DATE_PATTERN.search(question)
    if not match:
        return None

    if match.group("day_first"):
        day = match.group("day_first")
        month = match.group("month_first")
        year = match.group("year_first")
    else:
        day = match.group("day_second")
        month = match.group("month_second")
        year = match.group("year_second")
    year = year or str(datetime.utcnow().year)
    try:
        try:
            month_number = datetime.strptime(month, "%B").month
        except ValueError:
            month_number = datetime.strptime(month, "%b").month
        return datetime(int(year), month_number, int(day)).date()
    except ValueError as error:
        raise ValueError("Please use a valid date.") from error


def parse_requested_roll_numbers(question: str) -> list[str]:
    match = _ROLL_LIST_PATTERN.search(question)
    if not match:
        return []
    return re.findall(r"\d+", match.group("rolls"))


def answer_attendance_question(question, grade: str | None):
    student_query = Student.query
    if grade is not None:
        student_query = student_query.filter_by(year=grade)
    students = sorted(student_query.all(), key=student_roll_number_key)
    grade_scope = f"grade {grade}" if grade else "all grades"
    today = datetime.utcnow().date()
    target_date = parse_requested_date(question)
    if target_date is None:
        target_date, _ = _question_date(question, today)
    name_search_question = _NATURAL_DATE_PATTERN.sub(
        " ",
        re.sub(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}/\d{1,2}/\d{4}\b", " ", question),
    )
    name_search_question = re.sub(
        r"\b(?:(?:from|of)\s+)?(?:grade|class)\s+"
        r"(?:LKG|UKG|\d{1,2}(?:st|nd|rd|th)?)\b",
        " ",
        name_search_question,
        flags=re.IGNORECASE,
    )
    question_tokens = re.findall(r"[a-z0-9]+", name_search_question.casefold())
    requested_roll_numbers = parse_requested_roll_numbers(name_search_question)
    least_attendance_requested = is_least_attendance_question(question)
    all_attendance_details_requested = is_all_attendance_details_question(question)
    normalized_question = question.casefold()
    attendance_records_requested = any(
        term in normalized_question
        for term in (
            "attendance record", "attendance records", "attendance details",
            "attendance history", "attendence record", "attendence records",
            "attendence details", "attendence history",
        )
    )
    asks_present = bool(re.search(r"\bpresent\b", normalized_question))
    asks_absent = bool(re.search(r"\babsent\b", normalized_question))
    asks_both_statuses = asks_present and asks_absent
    wanted_status = next(
        (
            status for term, status in (
                ("leave", "Leave"),
                ("absent", "Absent"),
                ("present", "Present"),
            )
            if re.search(rf"\b{term}\b", normalized_question)
        ),
        None,
    )
    count_requested = bool(
        re.search(r"\b(how many|number|count|total)\b", normalized_question)
    )
    status_count_requested = bool(
        wanted_status and count_requested and not asks_both_statuses
    )

    student_ids = [student.id for student in students]
    date_attendance = {}
    if student_ids and not (
        least_attendance_requested or all_attendance_details_requested
    ):
        date_attendance = {
            record.student_id: record
            for record in Attendance.query.filter(
                Attendance.student_id.in_(student_ids),
                Attendance.date == target_date
            ).all()
        }

    def attendance_status(student):
        record = date_attendance.get(student.id)
        if not record:
            return "Absent", None
        return record.status or "Present", record.time

    def attendance_line(student):
        status, marked_time = attendance_status(student)
        suffix = f" at {marked_time}" if marked_time else ""
        student_grade = f", grade {student.year}" if grade is None else ""
        return (
            f"{student.name} ({student.roll_number}){student_grade} — "
            f"{status}{suffix}"
        )

    def attendance_record_message():
        return (
            f"Attendance record for {grade_scope} on {target_date} "
            f"({len(students)}):\n"
            + "\n".join(attendance_line(student) for student in students[:50])
        )

    full_name_matches = []
    for student in students:
        name_tokens = re.findall(r"[a-z0-9]+", student.name.casefold())
        if name_tokens and any(
            question_tokens[index:index + len(name_tokens)] == name_tokens
            for index in range(len(question_tokens) - len(name_tokens) + 1)
        ):
            full_name_matches.append(student)
    if full_name_matches:
        longest_name = max(
            len(re.findall(r"[a-z0-9]+", item.name.casefold()))
            for item in full_name_matches
        )
        matched_students = [
            item for item in full_name_matches
            if len(re.findall(r"[a-z0-9]+", item.name.casefold())) == longest_name
        ]
    else:
        matched_students = [
            student for student in students
            if any(
                len(token) >= 3 and token not in _NON_NAME_TOKENS and token in question_tokens
                for token in re.findall(r"[a-z0-9]+", student.name.casefold())
            )
            or re.search(
                rf"(?<![a-z0-9_-]){re.escape(student.roll_number.casefold())}(?![a-z0-9_-])",
                name_search_question.casefold()
            )
        ]

    if status_count_requested:
        matched_students = []

    if all_attendance_details_requested and not students:
        message = f"There are no students registered in {grade_scope}."
    elif all_attendance_details_requested:
        all_records = (
            Attendance.query.filter(Attendance.student_id.in_(student_ids))
            .order_by(
                Attendance.date.desc(),
                Attendance.time.desc(),
                Attendance.student_id,
            )
            .all()
        )
        students_by_id = {student.id: student for student in students}
        record_lines = [
            f"{students_by_id[record.student_id].name} "
            f"({students_by_id[record.student_id].roll_number})"
            f"{f', grade {students_by_id[record.student_id].year}' if grade is None else ''} — "
            f"{record.date} at {record.time or 'time not recorded'} — "
            f"{record.status or 'Present'}"
            for record in all_records
        ]
        students_with_records = {record.student_id for record in all_records}
        students_without_records = [
            student for student in students
            if student.id not in students_with_records
        ]
        message = (
            f"All-time attendance details for {grade_scope} "
            f"({len(all_records)} record(s)):\n"
            + ("\n".join(record_lines) if record_lines else "No attendance records.")
        )
        if students_without_records:
            message += "\nStudents with no attendance records: " + ", ".join(
                f"{student.name} ({student.roll_number})"
                for student in students_without_records
            )
    elif least_attendance_requested and not students:
        message = f"There are no students registered in {grade_scope}."
    elif least_attendance_requested:
        record_counts = dict(
            Attendance.query.with_entities(
                Attendance.student_id,
                func.count(Attendance.id),
            )
            .filter(Attendance.student_id.in_(student_ids))
            .group_by(Attendance.student_id)
            .all()
        )
        lowest_count = min(record_counts.get(student.id, 0) for student in students)
        least_attended = [
            student for student in students
            if record_counts.get(student.id, 0) == lowest_count
        ]
        attendance_unit = "entry" if lowest_count == 1 else "entries"
        message = (
            f"Lowest recorded attendance in {grade_scope}: {lowest_count} "
            f"all-time attendance {attendance_unit}.\nStudent(s):\n"
            + "\n".join(
                f"{student.name} ({student.roll_number})"
                f"{f', grade {student.year}' if grade is None else ''} — {lowest_count} record(s)"
                for student in least_attended[:50]
            )
        )
        if len(least_attended) > 50:
            message += f"\n…and {len(least_attended) - 50} more."
    elif requested_roll_numbers:
        requested_roll_keys = {
            str(int(roll)) for roll in requested_roll_numbers
        }
        requested_students = [
            student for student in students
            if student.roll_number.strip().isdigit()
            and str(int(student.roll_number.strip())) in requested_roll_keys
        ]
        missing_roll_numbers = [
            roll for roll in requested_roll_numbers
            if str(int(roll)) not in {
                str(int(student.roll_number.strip()))
                for student in requested_students
            }
        ]
        if status_count_requested:
            matching = [
                student for student in requested_students
                if attendance_status(student)[0].casefold()
                == wanted_status.casefold()
            ]
            message = (
                f"{len(matching)} of {len(requested_students)} requested student(s) "
                f"are marked {wanted_status} in {grade_scope} on {target_date}."
            )
        else:
            message = (
                f"Requested roll numbers in {grade_scope} on {target_date}:\n"
                + "\n".join(
                    attendance_line(student) for student in requested_students
                )
            )
        if missing_roll_numbers:
            message += (
                "\nRoll number(s) not found: "
                + ", ".join(dict.fromkeys(missing_roll_numbers))
            )
    elif len(matched_students) > 1:
        names = ", ".join(
            f"{student.name} ({student.roll_number})"
            for student in matched_students[:10]
        )
        message = (
            f"I found more than one matching student in {grade_scope}: "
            f"{names}. Please include a roll number."
        )
    elif len(matched_students) == 1:
        student = matched_students[0]
        history_requested = any(
            term in question.casefold()
            for term in ("history", "records", "how many times", "attendance count")
        ) and not _question_has_attendance_date(question)
        if history_requested:
            records = Attendance.query.filter_by(student_id=student.id).order_by(
                Attendance.date.desc(), Attendance.time.desc()
            ).all()
            history = [
                f"{record.date}: {record.status or 'Present'}"
                + (f" at {record.time}" if record.time else "")
                for record in records[:20]
            ]
            message = (
                f"{student.name} ({student.roll_number}) has {len(records)} "
                "attendance record(s)."
                + ("\n" + "\n".join(history) if history else "\nNo attendance records found.")
                + ("\nShowing the latest 20 records." if len(records) > 20 else "")
            )
        else:
            status, marked_time = attendance_status(student)
            time_message = f" Attendance was marked at {marked_time}." if marked_time else ""
            message = (
                f"{student.name} ({student.roll_number}) is {status} on {target_date}."
                f" Department: {student.department}; grade: {student.year or 'not set'}."
                f"{time_message}"
            )
    elif not students:
        message = f"There are no students registered in {grade_scope}."
    elif attendance_records_requested and _question_has_attendance_date(question):
        message = attendance_record_message()
    elif any(
        term in question.casefold()
        for term in ("total attendance", "attendance records", "attendance count")
    ):
        total_records = Attendance.query.filter(
            Attendance.student_id.in_(student_ids)
        ).count()
        message = (
            f"There are {len(students)} student(s) in {grade_scope} and "
            f"{total_records} attendance record(s) in total."
        )
    elif status_count_requested:
        matching = [
            student for student in students
            if attendance_status(student)[0].casefold() == wanted_status.casefold()
        ]
        verb = "is" if len(matching) == 1 else "are"
        noun = "student" if len(matching) == 1 else "students"
        message = (
            f"{len(matching)} {noun} {verb} marked {wanted_status} "
            f"in {grade_scope} on {target_date}."
        )
    elif asks_both_statuses:
        present_students = [
            student for student in students
            if attendance_status(student)[0].casefold() == "present"
        ]
        absent_students = [
            student for student in students
            if attendance_status(student)[0].casefold() == "absent"
        ]
        if count_requested:
            message = (
                f"On {target_date} in {grade_scope}: "
                f"{len(present_students)} Present, {len(absent_students)} Absent."
            )
        else:
            message = (
                f"Attendance on {target_date} in {grade_scope}:\n"
                f"Present ({len(present_students)}):\n"
                + "\n".join(
                    attendance_line(student) for student in present_students[:50]
                )
                + f"\nAbsent ({len(absent_students)}):\n"
                + "\n".join(
                    attendance_line(student) for student in absent_students[:50]
                )
            )
    elif any(term in question.casefold() for term in ("how many", "total", "count")) and any(
        term in question.casefold() for term in ("student", "learner", "registered")
    ):
        message = f"There are {len(students)} students registered in {grade_scope}."
    elif wanted_status:
        matching = [
            student for student in students
            if attendance_status(student)[0].casefold() == wanted_status.casefold()
        ]
        if matching:
            message = (
                f"{wanted_status} on {target_date} ({len(matching)}):\n"
                + "\n".join(attendance_line(student) for student in matching[:50])
            )
            if len(matching) > 50:
                message += f"\n…and {len(matching) - 50} more."
        else:
            message = (
                f"No students are marked {wanted_status.lower()} in {grade_scope} "
                f"on {target_date}."
            )
    elif any(
        term in question.casefold()
        for term in _STUDENT_LIST_TERMS
    ) or attendance_records_requested:
        message = (
            attendance_record_message()
            if attendance_records_requested
            else (
                f"Students in {grade_scope} and their attendance on {target_date} "
                f"({len(students)}):\n"
                + "\n".join(attendance_line(student) for student in students[:50])
            )
        )
        if len(students) > 50:
            message += f"\n…and {len(students) - 50} more."
    else:
        message = (
            f"I can answer questions about {grade_scope} using the current project records. "
            "Try “Is a student present today?”, “Who is absent?”, "
            "“How many students are registered?”, “List students”, or ask for a "
            "student's attendance history. For another date, include it as YYYY-MM-DD."
        )

    return message


def get_general_answer(question):
    question = question.strip().casefold()
    question = re.sub(r"[^\w\s]", "", question)
    question = re.sub(r"\s+", " ", question)

    # Greeting
    greetings = {
        "hi", "hlo", "hello", "hey", "heyy",
        "hii", "good morning", "good afternoon",
        "good evening"
    }

    if question in greetings:
        return "Hello! How can I help you?"

    # Help
    if question in {"help", "what can you do", "help me"}:
        return (
            "I can help with student details, attendance, "
            "grades, attendance history, and school records. "
            "Ask me a specific question."
        )

    return None
