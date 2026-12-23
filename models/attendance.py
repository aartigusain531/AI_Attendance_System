from datetime import datetime
from models.database import db, Student, Attendance, AttendanceSheetSync


class AttendanceManager:

    @staticmethod
    def mark_attendance(
        student_identifier,
        identifier="name",
        verification_method="Face + Voice"
    ):

        if isinstance(student_identifier, Student):
            student = student_identifier
        elif identifier == "roll":
            student = Student.query.filter_by(roll_number=student_identifier).first()
        else:
            student = Student.query.filter_by(name=student_identifier).first()

        if student is None:
            return False, "Student not found."

        today = datetime.now().date()

        # Check if already marked today
        existing = Attendance.query.filter_by(
            student_id=student.id,
            date=today
        ).first()

        updated_manual_status = False
        if existing and (existing.status or "Present").casefold() == "present":
            return False, "Attendance already marked today."

        if existing:
            if (existing.status or "").casefold() not in {"absent", "leave"}:
                return False, "Attendance already marked today."
            existing.status = "Present"
            existing.time = datetime.now().time()
            existing.verification_method = verification_method
            attendance = existing
            updated_manual_status = True
        else:
            attendance = Attendance(
                student_id=student.id,
                date=today,
                time=datetime.now().time(),
                status="Present",
                verification_method=verification_method
            )
            db.session.add(attendance)

        db.session.flush()
        sync_entry = AttendanceSheetSync.query.filter_by(
            attendance_id=attendance.id
        ).first()
        if sync_entry:
            sync_entry.synced_at = None
        else:
            db.session.add(AttendanceSheetSync(attendance_id=attendance.id))
        db.session.commit()

        update_message = (
            " The manual status was updated."
            if updated_manual_status
            else ""
        )
        return True, (
            f"Attendance marked for {student.name}.{update_message} "
            "Click Upload Attendance to sync it with Google Sheets."
        )

    @staticmethod
    def get_today_attendance():

        today = datetime.now().date()

        records = Attendance.query.filter_by(date=today).all()

        result = []

        for record in records:

            student = Student.query.get(record.student_id)

            result.append({
                "name": student.name,
                "roll": student.roll_number,
                "department": student.department,
                "time": str(record.time),
                "status": record.status
            })

        return result

    @staticmethod
    def total_students():
        return Student.query.count()

    @staticmethod
    def total_attendance():
        return Attendance.query.count()