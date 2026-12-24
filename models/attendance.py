from datetime import datetime
from models.database import db, Student, Attendance, AttendanceSheetSync


class AttendanceManager:

    @staticmethod
    def mark_leave_and_absent(student_roll_numbers, grade, target_date):
        students = Student.query.filter(
            Student.year == grade,
            Student.roll_number.in_(student_roll_numbers),
        ).all()
        students_by_roll = {student.roll_number: student for student in students}
        if len(students_by_roll) != len(student_roll_numbers):
            return False, "One or more selected students were not found in the assigned grade.", 404

        grade_students = Student.query.filter_by(year=grade).all()
        grade_student_ids = [student.id for student in grade_students]
        attendance_by_student = {
            attendance.student_id: attendance
            for attendance in Attendance.query.filter(
                Attendance.student_id.in_(grade_student_ids),
                Attendance.date == target_date,
            ).all()
        }

        selected_students = [
            students_by_roll[roll_number]
            for roll_number in student_roll_numbers
        ]
        present_students = [
            student.name
            for student in selected_students
            if (
                attendance_by_student.get(student.id)
                and (attendance_by_student[student.id].status or "Present").casefold() == "present"
            )
        ]
        if present_students:
            return False, (
                "Already marked Present via face/voice: "
                + ", ".join(present_students)
            ), 409

        attendance_records = []
        selected_ids = {student.id for student in selected_students}
        for student in grade_students:
            attendance = attendance_by_student.get(student.id)
            if student.id in selected_ids:
                if attendance:
                    attendance.status = "Leave"
                    attendance.time = None
                    attendance.verification_method = "Teacher Manual"
                else:
                    attendance = Attendance(
                        student_id=student.id,
                        date=target_date,
                        time=None,
                        status="Leave",
                        verification_method="Teacher Manual",
                    )
                    db.session.add(attendance)
            else:
                existing_status = (
                    (attendance.status or "Present").casefold()
                    if attendance
                    else None
                )
                if existing_status in {"present", "leave"}:
                    pass
                elif attendance:
                    attendance.status = "Absent"
                    attendance.time = None
                    attendance.verification_method = "Teacher Manual"
                else:
                    attendance = Attendance(
                        student_id=student.id,
                        date=target_date,
                        time=None,
                        status="Absent",
                        verification_method="Teacher Manual",
                    )
                    db.session.add(attendance)
            attendance_records.append(attendance)

        db.session.flush()
        attendance_ids = [attendance.id for attendance in attendance_records]
        sync_entries = {
            entry.attendance_id: entry
            for entry in AttendanceSheetSync.query.filter(
                AttendanceSheetSync.attendance_id.in_(attendance_ids)
            ).all()
        }
        for attendance in attendance_records:
            sync_entry = sync_entries.get(attendance.id)
            if sync_entry:
                sync_entry.synced_at = None
            else:
                db.session.add(AttendanceSheetSync(attendance_id=attendance.id))
        db.session.commit()

        leave_count = len(selected_students)
        absent_count = sum(
            1
            for student in grade_students
            if student.id not in selected_ids
            and (
                attendance_by_student.get(student.id) is None
                or (attendance_by_student[student.id].status or "Present").casefold()
                not in {"present", "leave"}
            )
        )
        return True, (
            f"{leave_count} student(s) marked Leave and "
            f"{absent_count} other student(s) marked Absent."
        ), 200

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