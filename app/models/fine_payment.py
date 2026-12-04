"""
FinePayment Model — Overdue Fine Collection & Receipt History (Phase 5).
"""

from datetime import datetime, timezone
from decimal import Decimal

from app import db


def utc_now():
    """Return current UTC datetime."""
    return datetime.now(timezone.utc)


class FinePayment(db.Model):
    """Records a staff-verified overdue fine payment against a BookIssue."""

    __tablename__ = "fine_payments"

    METHODS = ("Cash", "Card", "UPI", "Bank Transfer")

    id = db.Column(db.Integer, primary_key=True)
    book_issue_id = db.Column(
        db.Integer,
        db.ForeignKey("book_issues.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    student_id = db.Column(
        db.Integer,
        db.ForeignKey("students.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    recorded_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    amount_paid = db.Column(db.Numeric(10, 2), nullable=False)
    payment_method = db.Column(db.String(30), nullable=False, default="Cash")
    receipt_number = db.Column(db.String(40), unique=True, nullable=False, index=True)
    notes = db.Column(db.String(255), nullable=True)
    paid_at = db.Column(db.DateTime, default=utc_now, nullable=False, index=True)

    student = db.relationship(
        "Student",
        backref=db.backref("fine_payments", lazy="dynamic"),
    )
    recorded_by = db.relationship("User", foreign_keys=[recorded_by_user_id])

    @property
    def amount_decimal(self) -> Decimal:
        """Quantized Decimal payment amount."""
        return Decimal(str(self.amount_paid or 0)).quantize(Decimal("0.01"))

    def __repr__(self) -> str:
        return f"<FinePayment {self.receipt_number} Issue:{self.book_issue_id} Amount:{self.amount_paid}>"
