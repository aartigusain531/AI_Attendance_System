from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

# Initialize SQLAlchemy
db = SQLAlchemy()


# ==========================
# Student Table
# ==========================
class Student(db.Model):
    __tablename__ = "students"

    id = db.Column(db.Integer, primary_key=True)

    name = db.Column(db.String(100), nullable=False)

    roll_number = db.Column(db.String(50), unique=True, nullable=False)

    department = db.Column(db.String(100), nullable=False)

    year = db.Column(db.String(20))

    phone = db.Column(db.String(20))

    email = db.Column(db.String(100))

    face_folder = db.Column(db.String(255))

    voice_file = db.Column(db.String(255))

    registered_on = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )

    attendances = db.relationship(
        "Attendance",
        backref="student",
        lazy=True
    )

    def __repr__(self):
        return f"<Student {self.name}>"


def student_roll_number_key(student):
    roll_number = str(student.roll_number).strip()
    if roll_number.isdecimal():
        return (0, int(roll_number), roll_number)
    return (1, 0, roll_number.casefold())


# ==========================
# Attendance Table
# ==========================
class Attendance(db.Model):
    __tablename__ = "attendance"

    id = db.Column(db.Integer, primary_key=True)

    student_id = db.Column(
        db.Integer,
        db.ForeignKey("students.id"),
        nullable=False
    )

    date = db.Column(
        db.Date,
        default=datetime.utcnow().date
    )

    time = db.Column(
        db.Time,
        default=datetime.utcnow().time
    )

    status = db.Column(
        db.String(20),
        default="Present"
    )

    verification_method = db.Column(
        db.String(50),
        default="Face + Voice"
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )

    def __repr__(self):
        return f"<Attendance {self.student_id}>"


class AttendanceSheetSync(db.Model):
    __tablename__ = "attendance_sheet_sync"

    attendance_id = db.Column(
        db.Integer,
        db.ForeignKey("attendance.id"),
        primary_key=True
    )

    synced_at = db.Column(db.DateTime)

    attendance = db.relationship("Attendance")


# ==========================
# Admin Table
# ==========================
class Admin(db.Model):
    __tablename__ = "admins"

    id = db.Column(db.Integer, primary_key=True)

    username = db.Column(
        db.String(100),
        unique=True,
        nullable=False
    )

    password = db.Column(
        db.String(255),
        nullable=False
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )

    def __repr__(self):
        return f"<Admin {self.username}>"


# ==========================
# Teacher Table
# ==========================
class Teacher(db.Model):
    __tablename__ = "teachers"

    id = db.Column(db.Integer, primary_key=True)

    username = db.Column(
        db.String(100),
        unique=True,
        nullable=False
    )

    password = db.Column(
        db.String(255),
        nullable=False
    )

    assigned_grades = db.Column(
        db.JSON,
        nullable=False,
        default=list
    )

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )

    def __repr__(self):
        return f"<Teacher {self.username}>"


# ==========================
# Initialize Database
# ==========================
def init_database(app):
    db.init_app(app)

    with app.app_context():
        db.create_all()
        removed_admins = Admin.query.filter(Admin.username != "admin").delete(
            synchronize_session=False
        )
        if removed_admins:
            db.session.commit()