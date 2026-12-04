"""
User Model — Smart Library Management System (SLMS).
"""

from datetime import datetime, timezone
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

from app import db


def utc_now():
    """Return current UTC datetime."""
    return datetime.now(timezone.utc)


class User(db.Model, UserMixin):
    """User account model for administrators, librarians, and students."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="STUDENT")
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False)
    updated_at = db.Column(
        db.DateTime,
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )

    # Relationship to student profile (one-to-one)
    student = db.relationship(
        "Student",
        backref="user",
        uselist=False,
        cascade="all, delete-orphan",
    )

    # Relationship to librarian profile (one-to-one)
    librarian = db.relationship(
        "Librarian",
        backref="user",
        uselist=False,
        cascade="all, delete-orphan",
    )

    # ── Role constants ─────────────────────────────────────────────
    ROLE_ADMIN = "ADMIN"
    ROLE_LIBRARIAN = "LIBRARIAN"
    ROLE_STUDENT = "STUDENT"
    ALL_ROLES = [ROLE_ADMIN, ROLE_LIBRARIAN, ROLE_STUDENT]

    def set_password(self, password: str) -> None:
        """Hash and set the user's password."""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        """Verify the password against the stored hash."""
        return check_password_hash(self.password_hash, password)

    @property
    def is_admin(self) -> bool:
        return self.role == self.ROLE_ADMIN

    @property
    def is_librarian(self) -> bool:
        return self.role == self.ROLE_LIBRARIAN

    @property
    def is_student(self) -> bool:
        return self.role == self.ROLE_STUDENT

    def get_id(self):
        return str(self.id)

    def __repr__(self) -> str:
        return f"<User {self.email} ({self.role})>"
