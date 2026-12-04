"""
ReadingGoal Model — Monthly Reading Goals per Student (Phase 9.3).
"""

from datetime import datetime, timezone

from app import db


def utc_now():
    """Return current UTC datetime."""
    return datetime.now(timezone.utc)


class ReadingGoal(db.Model):
    """Stores a student's monthly book completion goal (`YYYY-MM`)."""

    __tablename__ = "reading_goals"
    __table_args__ = (
        db.UniqueConstraint("student_id", "goal_month", name="uq_reading_goal_student_month"),
    )

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer,
        db.ForeignKey("students.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    goal_month = db.Column(db.String(7), nullable=False, index=True)  # Format: YYYY-MM
    target_books = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    student = db.relationship(
        "Student",
        backref=db.backref("reading_goals", lazy="dynamic", cascade="all, delete-orphan"),
    )

    def __repr__(self) -> str:
        return f"<ReadingGoal student={self.student_id} month={self.goal_month} target={self.target_books}>"
