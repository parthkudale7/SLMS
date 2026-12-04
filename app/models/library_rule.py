"""
LibraryRule Model — Configurable Borrowing & Fine Policy Settings (Phase 5).
"""

from datetime import datetime, timezone
from decimal import Decimal

from app import db


def utc_now():
    """Return current UTC datetime."""
    return datetime.now(timezone.utc)


class LibraryRule(db.Model):
    """Institution-wide borrowing limits, loan duration, and daily fine settings."""

    __tablename__ = "library_settings"

    DEFAULT_MAX_BOOKS = 5
    DEFAULT_BORROW_DAYS = 14
    DEFAULT_FINE_PER_DAY = Decimal("5.00")

    id = db.Column(db.Integer, primary_key=True)
    max_books_per_student = db.Column(db.Integer, nullable=False, default=DEFAULT_MAX_BOOKS)
    default_borrow_days = db.Column(db.Integer, nullable=False, default=DEFAULT_BORROW_DAYS)
    fine_per_day = db.Column(db.Numeric(10, 2), nullable=False, default=DEFAULT_FINE_PER_DAY)
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now, nullable=False)
    updated_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    updated_by = db.relationship("User", foreign_keys=[updated_by_user_id])

    @classmethod
    def get_active_rules(cls) -> "LibraryRule":
        """Return the singleton active LibraryRule row, initializing defaults if absent."""
        rule = cls.query.order_by(cls.id.asc()).first()
        if rule is None:
            rule = cls(
                id=1,
                max_books_per_student=cls.DEFAULT_MAX_BOOKS,
                default_borrow_days=cls.DEFAULT_BORROW_DAYS,
                fine_per_day=cls.DEFAULT_FINE_PER_DAY,
            )
            db.session.add(rule)
            db.session.commit()
        return rule

    @property
    def fine_rate_decimal(self) -> Decimal:
        """Return fine per overdue day safely as a quantized Decimal."""
        return Decimal(str(self.fine_per_day or 0)).quantize(Decimal("0.01"))

    def __repr__(self) -> str:
        return (
            f"<LibraryRule max_books={self.max_books_per_student} "
            f"days={self.default_borrow_days} fine_per_day={self.fine_per_day}>"
        )
