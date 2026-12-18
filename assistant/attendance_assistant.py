
import re
from datetime import datetime, timedelta

from models.database import Attendance, Student

_NON_NAME_TOKENS = {
    "all", "absent", "attendance", "class", "count", "grade", "history",
    "is", "list", "many", "present", "registered", "roll", "show",
    "student", "students", "status", "today", "total", "who", "yesterday",
}

_LIVE_ATTENDANCE_TERMS = (
    "who is present", "who is absent", "list students", "student list",
    "attendance history", "attendance records", "how many students",
    "is present", "is absent", "roll number",
)


def is_live_attendance_question(question: str) -> bool:
    normalized = question.casefold()
    if any(term in normalized for term in _LIVE_ATTENDANCE_TERMS):
        return True
    has_status = re.search(r"\b(present|absent)\b", normalized)
    asks_about_roster = re.search(
        r"\b(student|students|learner|class|grade|today|yesterday|who|many|count|number)\b",
        normalized,
    )
    return bool(has_status and asks_about_roster)


def parse_requested_grade(question: str) -> tuple[bool, str | None]:
    normalized = question.casefold()
    grade_pattern = r"lkg|ukg|\d{1,2}(?:st|nd|rd|th)?"
    match = re.search(
        rf"\b(?:class|grade)\s*(?P<grade>{grade_pattern})\b", normalized
    )
    if not match:
        match = re.search(
            rf"\b(?P<grade>{grade_pattern})\s+(?:class|grade)\b", normalized
        )
    if not match:
        match = re.search(r"\b(?P<grade>lkg|ukg)\b", normalized)
    if not match:
        return False, None

    requested = match.group("grade")
    if requested in {"lkg", "ukg"}:
        return True, requested.upper()

    number_match = re.fullmatch(r"(\d{1,2})(?:st|nd|rd|th)?", requested)
    if not number_match:
        return True, None

    number = int(number_match.group(1))
    if not 1 <= number <= 12:
        return True, None

    suffix = "th"
    if number % 100 not in {11, 12, 13}:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return True, f"{number}{suffix}"


def answer_attendance_question(question, grade):
    students = Student.query.filter_by(year=grade).order_by(Student.roll_number).all()
    today = datetime.utcnow().date()
    date_match = re.search(r"\b\d{4}-\d{2}-\d{2}\b", question)
    name_search_question = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", "", question)
    question_tokens = re.findall(r"[a-z0-9]+", name_search_question.casefold())
    if date_match:
        try:
            target_date = datetime.strptime(date_match.group(), "%Y-%m-%d").date()
        except ValueError as error:
            raise ValueError("Please use a valid date in YYYY-MM-DD format.") from error
    elif re.search(r"\byesterday\b", question, re.IGNORECASE):
        target_date = today - timedelta(days=1)
    else:
        target_date = today

    student_ids = [student.id for student in students]
    date_attendance = {}
    if student_ids:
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
        return f"{student.name} ({student.roll_number}) — {status}{suffix}"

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

    normalized_question = question.casefold()
    wanted_status = (
        "Absent" if "absent" in normalized_question
        else "Present" if "present" in normalized_question
        else None
    )
    count_requested = bool(
        re.search(r"\b(how many|number|count|total)\b", normalized_question)
    )
    status_count_requested = bool(wanted_status and count_requested)
    if status_count_requested:
        matched_students = []

    if len(matched_students) > 1:
        names = ", ".join(
            f"{student.name} ({student.roll_number})"
            for student in matched_students[:10]
        )
        message = (
            f"I found more than one matching student in grade {grade}: "
            f"{names}. Please include a roll number."
        )
    elif len(matched_students) == 1:
        student = matched_students[0]
        history_requested = any(
            term in question.casefold()
            for term in ("history", "records", "how many times", "attendance count")
        )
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
        message = f"There are no students registered in grade {grade}."
    elif any(
        term in question.casefold()
        for term in ("total attendance", "attendance records", "attendance count")
    ):
        total_records = Attendance.query.filter(
            Attendance.student_id.in_(student_ids)
        ).count()
        message = (
            f"Grade {grade} has {len(students)} student(s) and "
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
            f"in grade {grade} on {target_date}."
        )
    elif any(term in question.casefold() for term in ("how many", "total", "count")) and any(
        term in question.casefold() for term in ("student", "learner", "registered")
    ):
        message = f"There are {len(students)} students registered in grade {grade}."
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
            message = f"No students are marked {wanted_status.lower()} on {target_date}."
    elif any(
        term in question.casefold()
        for term in ("all students", "list students", "student list", "show students")
    ):
        message = (
            f"Students in grade {grade} and their attendance on {target_date} "
            f"({len(students)}):\n"
            + "\n".join(attendance_line(student) for student in students[:50])
        )
        if len(students) > 50:
            message += f"\n…and {len(students) - 50} more."
    else:
        message = (
            f"I can answer questions about grade {grade} using the current project records. "
            "Try “Is a student present today?”, “Who is absent?”, "
            "“How many students are present?”, “How many students are registered?”, "
            "“List students”, or ask for a student's attendance history. For "
            "another date, include it as YYYY-MM-DD."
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
            "I can help with app setup, login and grade access, student "
            "registration, camera and voice verification, attendance, reports, "
            "privacy, and troubleshooting. Ask a specific question or tell me "
            "the page and error you are seeing."
        )

    return None
