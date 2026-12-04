"""
Category Model — Book Subject Classification (Phase 4).
"""

from datetime import datetime, timezone

from app import db


def utc_now():
    """Return current UTC datetime."""
    return datetime.now(timezone.utc)


class Category(db.Model):
    """Book category/subject classification."""

    __tablename__ = "categories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False, index=True)
    description = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)

    books = db.relationship("Book", backref="category", lazy="dynamic")

    def __repr__(self) -> str:
        return f"<Category {self.name}>"
