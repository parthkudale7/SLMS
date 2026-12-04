"""
Student Model — Smart Library Management System (SLMS).
"""

from app import db


class Student(db.Model):
    """Student profile details linked to a User account."""

    __tablename__ = "students"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    student_id = db.Column(
        db.String(50),
        unique=True,
        nullable=True,
        index=True,
    )
    roll_number = db.Column(
        db.String(50),
        unique=True,
        nullable=False,
        index=True,
    )
    department = db.Column(db.String(100), nullable=False)
    academic_year = db.Column(db.String(50), nullable=False)
    phone_number = db.Column(db.String(20), nullable=True)
    reading_interests = db.Column(db.String(255), nullable=True)

    @property
    def display_student_id(self) -> str:
        """Return institutional student ID or a deterministic fallback for legacy records."""
        return self.student_id or f"STU-{self.id:04d}"

    def __repr__(self) -> str:
        return f"<Student ID:{self.display_student_id} Roll:{self.roll_number} Dept:{self.department}>"
