"""
Data Management Models — Backups, Scheduled Settings & Export History (Phase 12).
"""

from datetime import datetime, timezone

from app import db


def utc_now():
    """Return current UTC datetime."""
    return datetime.now(timezone.utc)


class BackupRecord(db.Model):
    """Metadata ledger for verified database backup archives stored outside web root."""

    __tablename__ = "backup_records"

    TYPE_MANUAL = "MANUAL"
    TYPE_SCHEDULED = "SCHEDULED"
    TYPE_SAFETY = "PRE_RESTORE_SAFETY"

    STATUS_SUCCESS = "SUCCESS"
    STATUS_FAILED = "FAILED"

    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(180), unique=True, nullable=False)
    backup_type = db.Column(db.String(30), nullable=False, default=TYPE_MANUAL, index=True)
    status = db.Column(db.String(20), nullable=False, default=STATUS_SUCCESS, index=True)
    file_size_bytes = db.Column(db.Integer, nullable=False, default=0)
    checksum_sha256 = db.Column(db.String(64), nullable=True)
    total_records = db.Column(db.Integer, nullable=False, default=0)
    tables_count = db.Column(db.Integer, nullable=False, default=0)
    notes = db.Column(db.String(255), nullable=True)
    created_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by_name = db.Column(db.String(100), nullable=False, default="System")
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False, index=True)

    created_by = db.relationship("User", foreign_keys=[created_by_user_id])

    @property
    def size_label(self) -> str:
        size = int(self.file_size_bytes or 0)
        if size < 1024:
            return f"{size} B"
        if size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        return f"{size / (1024 * 1024):.2f} MB"


class BackupScheduleSetting(db.Model):
    """Singleton configuration row for automatic scheduled backups & retention."""

    __tablename__ = "backup_schedule_settings"

    FREQ_HOURLY = "HOURLY"
    FREQ_DAILY = "DAILY"
    FREQ_WEEKLY = "WEEKLY"
    ALLOWED_FREQUENCIES = (FREQ_HOURLY, FREQ_DAILY, FREQ_WEEKLY)

    id = db.Column(db.Integer, primary_key=True)
    is_enabled = db.Column(db.Boolean, default=False, nullable=False)
    frequency = db.Column(db.String(20), default=FREQ_DAILY, nullable=False)
    retention_count = db.Column(db.Integer, default=7, nullable=False)
    last_run_at = db.Column(db.DateTime, nullable=True)
    last_status = db.Column(db.String(20), nullable=True)
    last_error = db.Column(db.String(255), nullable=True)
    updated_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at = db.Column(db.DateTime, default=utc_now, onupdate=utc_now, nullable=False)

    updated_by = db.relationship("User", foreign_keys=[updated_by_user_id])

    @classmethod
    def get_settings(cls) -> "BackupScheduleSetting":
        row = cls.query.order_by(cls.id.asc()).first()
        if row is None:
            row = cls(
                id=1,
                is_enabled=False,
                frequency=cls.FREQ_DAILY,
                retention_count=7,
            )
            db.session.add(row)
            db.session.commit()
        return row


class DataExportLog(db.Model):
    """Audit trail of CSV data exports downloaded by administrators."""

    __tablename__ = "data_export_logs"

    id = db.Column(db.Integer, primary_key=True)
    export_type = db.Column(db.String(40), nullable=False, index=True)
    file_format = db.Column(db.String(16), nullable=False, default="CSV")
    row_count = db.Column(db.Integer, nullable=False, default=0)
    exported_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    exported_by_name = db.Column(db.String(100), nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now, nullable=False, index=True)

    exported_by = db.relationship("User", foreign_keys=[exported_by_user_id])
