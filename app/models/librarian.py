"""
Librarian Model — Smart Library Management System (SLMS).
"""

from app import db


class Librarian(db.Model):
    """Librarian staff profile details linked 1:1 to a User account."""

    __tablename__ = "librarians"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    staff_id = db.Column(
        db.String(50),
        unique=True,
        nullable=True,
        index=True,
    )
    department = db.Column(db.String(100), nullable=False, default="General Library")
    phone_number = db.Column(db.String(20), nullable=True)

    @property
    def display_staff_id(self) -> str:
        """Return institutional staff ID or deterministic fallback for legacy records."""
        return self.staff_id or f"LIB-{self.user_id:04d}"

    def __repr__(self) -> str:
        return f"<Librarian StaffID:{self.display_staff_id} Dept:{self.department}>"
