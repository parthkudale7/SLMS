"""
Notification Models — Student Notifications, Preferences & Announcements (Phase 9.5).
"""

from datetime import datetime, timezone

from app import db


def utc_now():
    """Return current UTC datetime."""
    return datetime.now(timezone.utc)


class StudentNotification(db.Model):
    """Persisted notification item scoped strictly to a single Student."""

    __tablename__ = "student_notifications"
    __table_args__ = (
        db.UniqueConstraint("student_id", "dedup_key", name="uq_student_notif_dedup"),
    )

    # Mandatory operational notification types
    TYPE_BOOK_ISSUED = "BOOK_ISSUED"
    TYPE_BOOK_RETURNED = "BOOK_RETURNED"
    TYPE_RECORD_UPDATED = "RECORD_UPDATED"
    TYPE_DUE_SOON = "DUE_SOON"
    TYPE_DUE_TODAY = "DUE_TODAY"
    TYPE_OVERDUE = "OVERDUE"
    TYPE_FINE_UPDATED = "FINE_UPDATED"
    TYPE_FINE_PAID = "FINE_PAID"
    TYPE_ANNOUNCEMENT = "ANNOUNCEMENT"

    # Optional personalized reading intelligence types (user preference controlled)
    TYPE_RECOMMENDATION = "RECOMMENDATION"
    TYPE_GOAL_REMINDER = "GOAL_REMINDER"
    TYPE_NEW_BOOK = "NEW_BOOK"

    MANDATORY_TYPES = frozenset({
        TYPE_BOOK_ISSUED,
        TYPE_BOOK_RETURNED,
        TYPE_RECORD_UPDATED,
        TYPE_DUE_SOON,
        TYPE_DUE_TODAY,
        TYPE_OVERDUE,
        TYPE_FINE_UPDATED,
        TYPE_FINE_PAID,
        TYPE_ANNOUNCEMENT,
    })

    OPTIONAL_TYPES = frozenset({
        TYPE_RECOMMENDATION,
        TYPE_GOAL_REMINDER,
        TYPE_NEW_BOOK,
    })

    BADGE_META = {
        TYPE_BOOK_ISSUED: ("Issued", "book-open", "info"),
        TYPE_BOOK_RETURNED: ("Returned", "check-circle-2", "success"),
        TYPE_RECORD_UPDATED: ("Borrowing Update", "refresh-cw", "info"),
        TYPE_DUE_SOON: ("Due Soon", "clock", "warning"),
        TYPE_DUE_TODAY: ("Due Soon", "clock", "warning"),
        TYPE_OVERDUE: ("Overdue Alert", "alert-triangle", "danger"),
        TYPE_FINE_UPDATED: ("Fine Alert", "receipt", "danger"),
        TYPE_FINE_PAID: ("Payment Receipt", "badge-check", "success"),
        TYPE_ANNOUNCEMENT: ("Announcement", "megaphone", "primary"),
        TYPE_RECOMMENDATION: ("For You", "sparkles", "primary"),
        TYPE_GOAL_REMINDER: ("Reading Goal", "target", "info"),
        TYPE_NEW_BOOK: ("New Book", "book-plus", "info"),
    }

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer,
        db.ForeignKey("students.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    notification_type = db.Column(db.String(40), nullable=False, index=True)
    category = db.Column(db.String(20), nullable=False, default="info")
    title = db.Column(db.String(180), nullable=False)
    message = db.Column(db.Text, nullable=False)
    dedup_key = db.Column(db.String(120), nullable=True)
    related_record_type = db.Column(db.String(40), nullable=True)
    related_record_id = db.Column(db.Integer, nullable=True)
    target_section = db.Column(db.String(40), nullable=False, default="history")
    target_url = db.Column(db.String(255), nullable=True)
    is_read = db.Column(db.Boolean, default=False, nullable=False, index=True)
    read_at = db.Column(db.DateTime, nullable=True)
    is_dismissed = db.Column(db.Boolean, default=False, nullable=False, index=True)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False, index=True)

    student = db.relationship(
        "Student",
        backref=db.backref("notifications", lazy="dynamic", cascade="all, delete-orphan"),
    )

    @property
    def badge(self) -> str:
        return self.BADGE_META.get(self.notification_type, ("Alert", "bell", "info"))[0]

    @property
    def icon(self) -> str:
        return self.BADGE_META.get(self.notification_type, ("Alert", "bell", "info"))[1]

    @property
    def is_urgent(self) -> bool:
        return self.notification_type in (
            self.TYPE_OVERDUE,
            self.TYPE_DUE_TODAY,
            self.TYPE_DUE_SOON,
            self.TYPE_FINE_UPDATED,
        )

    def mark_read(self) -> None:
        if not self.is_read:
            self.is_read = True
            self.read_at = utc_now()

    def __repr__(self) -> str:
        return f"<StudentNotification #{self.id} student={self.student_id} type={self.notification_type} read={self.is_read}>"


class NotificationPreference(db.Model):
    """Student opt-in settings for optional reading & catalog notifications."""

    __tablename__ = "notification_preferences"

    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(
        db.Integer,
        db.ForeignKey("students.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    enable_recommendations = db.Column(db.Boolean, default=True, nullable=False)
    enable_goal_reminders = db.Column(db.Boolean, default=True, nullable=False)
    enable_new_books = db.Column(db.Boolean, default=True, nullable=False)
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    student = db.relationship(
        "Student",
        backref=db.backref("notification_preference", uselist=False, cascade="all, delete-orphan"),
    )

    @classmethod
    def get_or_create_for_student(cls, student_id: int) -> "NotificationPreference":
        pref = cls.query.filter_by(student_id=student_id).first()
        if pref is None:
            pref = cls(
                student_id=student_id,
                enable_recommendations=True,
                enable_goal_reminders=True,
                enable_new_books=True,
            )
            db.session.add(pref)
            db.session.commit()
        return pref


class LibraryAnnouncement(db.Model):
    """Staff-published library announcements broadcast to students without exposing PII."""

    __tablename__ = "library_announcements"

    AUDIENCE_ALL = "ALL_STUDENTS"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(160), nullable=False)
    message = db.Column(db.Text, nullable=False)
    target_audience = db.Column(db.String(80), nullable=False, default=AUDIENCE_ALL)
    sender_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    sender_name = db.Column(db.String(100), nullable=False)
    sender_role = db.Column(db.String(20), nullable=False)
    recipients_count = db.Column(db.Integer, default=0, nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False, index=True)

    sender = db.relationship("User", foreign_keys=[sender_user_id])

    @property
    def audience_label(self) -> str:
        if not self.target_audience or self.target_audience == self.AUDIENCE_ALL:
            return "All Active Students"
        if self.target_audience.startswith("DEPT:"):
            return f"Department: {self.target_audience[5:]}"
        return self.target_audience
