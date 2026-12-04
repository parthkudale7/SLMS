"""
BookIssue Model — Circulation & Borrowing Transactions (Phase 5).
"""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Optional

from app import db


def utc_now():
    """Return current UTC datetime."""
    return datetime.now(timezone.utc)


class BookIssue(db.Model):
    """Represents a single book issue/borrowing transaction linked to a Student and Book."""

    __tablename__ = "book_issues"

    STATUS_ISSUED = "ISSUED"
    STATUS_OVERDUE = "OVERDUE"
    STATUS_RETURNED = "RETURNED"

    id = db.Column(db.Integer, primary_key=True)
    transaction_code = db.Column(db.String(32), unique=True, nullable=False, index=True)
    student_id = db.Column(
        db.Integer,
        db.ForeignKey("students.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    book_id = db.Column(
        db.Integer,
        db.ForeignKey("books.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    issued_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    returned_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    issue_date = db.Column(db.Date, nullable=False, index=True)
    due_date = db.Column(db.Date, nullable=False, index=True)
    return_date = db.Column(db.Date, nullable=True, index=True)
    status = db.Column(db.String(20), nullable=False, default=STATUS_ISSUED, index=True)
    daily_fine_rate = db.Column(db.Numeric(10, 2), nullable=False, default=Decimal("5.00"))
    fine_amount = db.Column(db.Numeric(10, 2), nullable=False, default=Decimal("0.00"))
    remarks = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False, index=True)
    updated_at = db.Column(
        db.DateTime,
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )

    student = db.relationship(
        "Student",
        backref=db.backref("book_issues", lazy="dynamic"),
    )
    book = db.relationship(
        "Book",
        backref=db.backref("book_issues", lazy="dynamic"),
    )
    issued_by = db.relationship("User", foreign_keys=[issued_by_user_id])
    returned_by = db.relationship("User", foreign_keys=[returned_by_user_id])
    fine_payments = db.relationship(
        "FinePayment",
        backref="issue",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )

    @property
    def is_returned(self) -> bool:
        """Return True when the book has been returned."""
        return self.return_date is not None or (self.status or "").upper() == self.STATUS_RETURNED

    def overdue_days(self, as_of: Optional[date] = None) -> int:
        """
        Calculate overdue days accurately.
        - Active loan: max(0, (today - due_date).days)
        - Returned loan: max(0, (return_date - due_date).days)
        """
        if not self.due_date:
            return 0
        ref_date = self.return_date if self.is_returned and self.return_date else (as_of or date.today())
        return max(0, (ref_date - self.due_date).days)

    def effective_status(self, as_of: Optional[date] = None) -> str:
        """
        Determine live transaction status.
        Returned books are never marked as overdue.
        """
        if self.is_returned:
            return self.STATUS_RETURNED
        ref_date = as_of or date.today()
        if self.due_date and ref_date > self.due_date:
            return self.STATUS_OVERDUE
        return self.STATUS_ISSUED

    def computed_fine(
        self,
        as_of: Optional[date] = None,
        fine_rate: Optional[Decimal] = None,
    ) -> Decimal:
        """
        Return frozen fine for returned transactions or live accrued fine for active overdue loans.
        """
        if self.is_returned:
            return Decimal(str(self.fine_amount or 0)).quantize(Decimal("0.01"))

        days = self.overdue_days(as_of=as_of)
        if days <= 0:
            return Decimal("0.00")

        if fine_rate is not None:
            rate = Decimal(str(fine_rate))
        else:
            from app.models.library_rule import LibraryRule

            rate = LibraryRule.get_active_rules().fine_rate_decimal

        return (Decimal(days) * rate).quantize(Decimal("0.01"))

    @property
    def paid_amount(self) -> Decimal:
        """Sum of all fine payments recorded against this transaction."""
        total = Decimal("0.00")
        for payment in self.fine_payments.all():
            total += Decimal(str(payment.amount_paid or 0))
        return total.quantize(Decimal("0.01"))

    def outstanding_fine(
        self,
        as_of: Optional[date] = None,
        fine_rate: Optional[Decimal] = None,
    ) -> Decimal:
        """Return remaining unpaid fine balance (minimum 0.00)."""
        due = self.computed_fine(as_of=as_of, fine_rate=fine_rate)
        remaining = due - self.paid_amount
        return max(Decimal("0.00"), remaining).quantize(Decimal("0.01"))

    def __repr__(self) -> str:
        return f"<BookIssue {self.transaction_code} Book:{self.book_id} Student:{self.student_id} [{self.effective_status()}]>"
