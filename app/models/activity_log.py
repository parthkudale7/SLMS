"""
ActivityLog Model — Audit & Activity Tracking System (Phase 3.5).
"""

from datetime import datetime, timezone

from app import db


def utc_now():
    """Return current UTC datetime."""
    return datetime.now(timezone.utc)


class ActivityLog(db.Model):
    """Immutable audit trail entry for authentication and administrative events."""

    __tablename__ = "activity_logs"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    actor_name = db.Column(db.String(100), nullable=False, default="Unknown")
    actor_email = db.Column(db.String(120), nullable=False, index=True)
    action = db.Column(db.String(64), nullable=False, index=True)
    description = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False, default="SUCCESS", index=True)
    related_record_type = db.Column(db.String(50), nullable=True)
    related_record_id = db.Column(db.Integer, nullable=True, index=True)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False, index=True)

    user = db.relationship(
        "User",
        backref=db.backref("activity_logs", lazy="dynamic"),
    )

    # ── Action Constants ───────────────────────────────────────────
    ACTION_LOGIN_SUCCESS = "LOGIN_SUCCESS"
    ACTION_LOGIN_FAILED = "LOGIN_FAILED"
    ACTION_LOGOUT = "LOGOUT"
    ACTION_STUDENT_REGISTERED = "STUDENT_REGISTERED"
    ACTION_STUDENT_CREATED = "STUDENT_CREATED"
    ACTION_STUDENT_UPDATED = "STUDENT_UPDATED"
    ACTION_STUDENT_ACTIVATED = "STUDENT_ACTIVATED"
    ACTION_STUDENT_DEACTIVATED = "STUDENT_DEACTIVATED"
    ACTION_LIBRARIAN_CREATED = "LIBRARIAN_CREATED"
    ACTION_LIBRARIAN_UPDATED = "LIBRARIAN_UPDATED"
    ACTION_LIBRARIAN_PASSWORD_RESET = "LIBRARIAN_PASSWORD_RESET"
    ACTION_LIBRARIAN_ACTIVATED = "LIBRARIAN_ACTIVATED"
    ACTION_LIBRARIAN_DEACTIVATED = "LIBRARIAN_DEACTIVATED"
    ACTION_BOOK_CREATED = "BOOK_CREATED"
    ACTION_BOOK_UPDATED = "BOOK_UPDATED"
    ACTION_BOOK_DELETED = "BOOK_DELETED"
    ACTION_CATEGORY_CREATED = "CATEGORY_CREATED"
    ACTION_CATEGORY_UPDATED = "CATEGORY_UPDATED"
    ACTION_CATEGORY_DELETED = "CATEGORY_DELETED"
    ACTION_BOOK_ISSUED = "BOOK_ISSUED"
    ACTION_BOOK_RETURNED = "BOOK_RETURNED"
    ACTION_BOOK_MARKED_OVERDUE = "BOOK_MARKED_OVERDUE"
    ACTION_FINE_PAYMENT_RECORDED = "FINE_PAYMENT_RECORDED"
    ACTION_BORROWING_RULE_UPDATED = "BORROWING_RULE_UPDATED"
    ACTION_REPORT_EXPORTED = "REPORT_EXPORTED"
    ACTION_STUDENT_PROFILE_UPDATED = "STUDENT_PROFILE_UPDATED"
    ACTION_STUDENT_PASSWORD_CHANGED = "STUDENT_PASSWORD_CHANGED"
    ACTION_ANNOUNCEMENT_PUBLISHED = "ANNOUNCEMENT_PUBLISHED"
    ACTION_BACKUP_CREATED = "BACKUP_CREATED"
    ACTION_DATABASE_RESTORED = "DATABASE_RESTORED"
    ACTION_DATA_EXPORTED = "DATA_EXPORTED"

    ACCOUNT_CHANGE_ACTIONS = (
        ACTION_STUDENT_REGISTERED,
        ACTION_STUDENT_CREATED,
        ACTION_STUDENT_UPDATED,
        ACTION_STUDENT_ACTIVATED,
        ACTION_STUDENT_DEACTIVATED,
        ACTION_LIBRARIAN_CREATED,
        ACTION_LIBRARIAN_UPDATED,
        ACTION_LIBRARIAN_PASSWORD_RESET,
        ACTION_LIBRARIAN_ACTIVATED,
        ACTION_LIBRARIAN_DEACTIVATED,
    )

    ACTION_LABELS = {
        ACTION_LOGIN_SUCCESS: "Successful Login",
        ACTION_LOGIN_FAILED: "Failed Login",
        ACTION_LOGOUT: "Logout",
        ACTION_STUDENT_REGISTERED: "Student Registration",
        ACTION_STUDENT_CREATED: "Student Created",
        ACTION_STUDENT_UPDATED: "Student Updated",
        ACTION_STUDENT_ACTIVATED: "Student Activated",
        ACTION_STUDENT_DEACTIVATED: "Student Deactivated",
        ACTION_LIBRARIAN_CREATED: "Librarian Created",
        ACTION_LIBRARIAN_UPDATED: "Librarian Updated",
        ACTION_LIBRARIAN_PASSWORD_RESET: "Librarian Password Reset",
        ACTION_LIBRARIAN_ACTIVATED: "Librarian Activated",
        ACTION_LIBRARIAN_DEACTIVATED: "Librarian Deactivated",
        ACTION_BOOK_CREATED: "Book Created",
        ACTION_BOOK_UPDATED: "Book Updated",
        ACTION_BOOK_DELETED: "Book Deleted",
        ACTION_CATEGORY_CREATED: "Category Created",
        ACTION_CATEGORY_UPDATED: "Category Updated",
        ACTION_CATEGORY_DELETED: "Category Deleted",
        ACTION_BOOK_ISSUED: "Book Issued",
        ACTION_BOOK_RETURNED: "Book Returned",
        ACTION_BOOK_MARKED_OVERDUE: "Book Marked Overdue",
        ACTION_FINE_PAYMENT_RECORDED: "Fine Payment Recorded",
        ACTION_BORROWING_RULE_UPDATED: "Borrowing Rule Updated",
        ACTION_REPORT_EXPORTED: "Report Exported",
        ACTION_STUDENT_PROFILE_UPDATED: "Student Profile Updated",
        ACTION_STUDENT_PASSWORD_CHANGED: "Student Password Changed",
        ACTION_ANNOUNCEMENT_PUBLISHED: "Announcement Published",
        ACTION_BACKUP_CREATED: "Database Backup Created",
        ACTION_DATABASE_RESTORED: "Database Restored",
        ACTION_DATA_EXPORTED: "Data Exported",
    }

    STATUS_SUCCESS = "SUCCESS"
    STATUS_FAILED = "FAILED"

    @property
    def action_label(self) -> str:
        """Human-readable display name for the activity type."""
        return self.ACTION_LABELS.get(self.action, self.action.replace("_", " ").title())

    def __repr__(self) -> str:
        return f"<ActivityLog #{self.id} {self.action} ({self.status}) by {self.actor_email}>"
