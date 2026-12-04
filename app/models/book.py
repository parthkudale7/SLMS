"""
Book Model — Library Catalog & Inventory (Phase 4).
"""

from datetime import datetime, timezone

from sqlalchemy.orm import validates

from app import db


def utc_now():
    """Return current UTC datetime."""
    return datetime.now(timezone.utc)


class Book(db.Model):
    """Library book title and physical copy inventory record."""

    __tablename__ = "books"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False, index=True)
    isbn = db.Column(db.String(32), unique=True, nullable=False, index=True)
    author = db.Column(db.String(150), nullable=False, index=True)
    publisher = db.Column(db.String(150), nullable=False)
    category_id = db.Column(
        db.Integer,
        db.ForeignKey("categories.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    publication_year = db.Column(db.Integer, nullable=False, index=True)
    description = db.Column(db.Text, nullable=True)
    cover_image = db.Column(db.String(255), nullable=True)
    total_copies = db.Column(db.Integer, nullable=False, default=1)
    available_copies = db.Column(db.Integer, nullable=False, default=1)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False, index=True)
    updated_at = db.Column(
        db.DateTime,
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )

    @validates("total_copies", "available_copies")
    def validate_inventory_counts(self, key: str, value: int) -> int:
        """Prevent negative or invalid inventory counts at the ORM boundary."""
        try:
            num = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{key} must be an integer.") from exc

        if num < 0:
            raise ValueError(f"{key} cannot be negative.")
        if key == "total_copies" and num < 1:
            raise ValueError("total_copies must be at least 1.")
        if key == "available_copies" and self.total_copies is not None and num > int(self.total_copies):
            raise ValueError("available_copies cannot exceed total_copies.")
        return num

    @property
    def issued_copies(self) -> int:
        """Number of physical copies currently issued out."""
        return max(0, (self.total_copies or 0) - (self.available_copies or 0))

    @property
    def is_available(self) -> bool:
        """Return True if at least one copy is available to borrow."""
        return (self.available_copies or 0) > 0

    @property
    def status_label(self) -> str:
        """Human-readable availability status."""
        return "Available" if self.is_available else "Out of Stock"

    def __repr__(self) -> str:
        return f"<Book '{self.title}' ISBN:{self.isbn} ({self.available_copies}/{self.total_copies})>"
