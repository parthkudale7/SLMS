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
    roll_number = db.Column(
        db.String(50),
        unique=True,
        nullable=False,
        index=True,
    )
    department = db.Column(db.String(100), nullable=False)
    academic_year = db.Column(db.String(50), nullable=False)
    phone_number = db.Column(db.String(20), nullable=True)

    def __repr__(self) -> str:
        return f"<Student Roll:{self.roll_number} Dept:{self.department}>"
