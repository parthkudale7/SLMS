"""
Backup, Recovery & Data Management Service (Phase 12).

Features:
- Dialect-independent verified database snapshot archives (`.zip` storing `manifest.json`,
  `schema.json`, and SHA-256 checksummed `data.json` outside public web root)
- Zero exposure of plaintext passwords, database URIs, or server secrets
- Controlled restoration requiring explicit confirmation, integrity verification,
  automatic pre-restore safety backup, and atomic transactional rollback
- Configurable scheduled backups with retention pruning and audit logging
- Safe CSV data exports for students, librarians, books, borrowing, fines & analytics
"""

import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
from io import BytesIO, StringIO
import json
import os
import re
from typing import Any, Optional
import zipfile

from flask import current_app
from sqlalchemy import Date, DateTime, Integer, Numeric, Boolean, func, inspect, text
from sqlalchemy.orm import joinedload

from app import db
from app.models.activity_log import ActivityLog
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.category import Category
from app.models.dashboard_preference import AdminDashboardPreference
from app.models.data_management import (
    BackupRecord,
    BackupScheduleSetting,
    DataExportLog,
)
from app.models.fine_payment import FinePayment
from app.models.librarian import Librarian
from app.models.library_rule import LibraryRule
from app.models.notification import (
    LibraryAnnouncement,
    NotificationPreference,
    StudentNotification,
)
from app.models.reading_goal import ReadingGoal
from app.models.student import Student
from app.models.user import User
from app.services.admin_intelligence_service import (
    get_advanced_overview_metrics,
    get_system_health_status,
)
from app.services.audit_service import record_activity


BACKUP_FORMAT_VERSION = "SLMS_BACKUP_V1"
MAX_RESTORE_UPLOAD_BYTES = 16 * 1024 * 1024
SAFE_BACKUP_FILENAME_RE = re.compile(r"^[A-Za-z0-9_.-]+\.zip$")

# Strict dependency order (parents before children) for backup & atomic restore
BACKUP_MODELS = [
    User,
    Student,
    Librarian,
    Category,
    Book,
    LibraryRule,
    BookIssue,
    FinePayment,
    ReadingGoal,
    StudentNotification,
    NotificationPreference,
    LibraryAnnouncement,
    AdminDashboardPreference,
    ActivityLog,
]

REQUIRED_RESTORE_TABLES = ("users", "students", "books", "categories", "book_issues")

EXPORT_DATASETS = {
    "students": "Student Records (CSV)",
    "librarians": "Librarian Records (CSV)",
    "books": "Book Inventory (CSV)",
    "borrowing": "Borrowing History (CSV)",
    "fines": "Fine & Payment Records (CSV)",
    "analytics": "System Analytics Summary (CSV)",
}


class BackupError(ValueError):
    """Domain error raised when backup creation, validation, or restore fails."""


def get_backup_directory() -> str:
    """
    Return the non-public backup directory path outside `app/static/`.
    Uses a separate `test_backups` folder automatically during Flask testing.
    """
    configured = current_app.config.get("BACKUP_DIR")
    if configured:
        os.makedirs(configured, exist_ok=True)
        return configured

    folder_name = "test_backups" if current_app.config.get("TESTING") else "backups"
    target = os.path.join(current_app.instance_path, folder_name)
    os.makedirs(target, exist_ok=True)
    return target


def resolve_safe_backup_path(filename: str) -> str:
    """Validate filename strictly and prevent path traversal outside backup directory."""
    cleaned = (filename or "").strip()
    if not SAFE_BACKUP_FILENAME_RE.match(cleaned) or ".." in cleaned or "/" in cleaned or "\\" in cleaned:
        raise BackupError("Invalid backup filename.")

    base_dir = os.path.realpath(get_backup_directory())
    candidate = os.path.realpath(os.path.join(base_dir, cleaned))
    if os.path.commonpath([base_dir, candidate]) != base_dir or candidate == base_dir:
        raise BackupError("Unsafe backup file path rejected.")
    return candidate


def _serialize_value(value: Any) -> Any:
    """Convert SQLAlchemy Python values into deterministic JSON-serializable values."""
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def _deserialize_column_value(col, raw_val: Any) -> Any:
    """Parse stored JSON values back into exact SQLAlchemy column Python types."""
    if raw_val is None:
        return None

    col_type = col.type
    if isinstance(col_type, Boolean):
        if isinstance(raw_val, bool):
            return raw_val
        return str(raw_val).lower() in ("1", "true", "yes")
    if isinstance(col_type, Integer):
        return int(raw_val)
    if isinstance(col_type, Numeric):
        return Decimal(str(raw_val))
    if isinstance(col_type, DateTime):
        if isinstance(raw_val, datetime):
            return raw_val
        dt = datetime.fromisoformat(str(raw_val))
        return dt.replace(tzinfo=None) if dt.tzinfo is not None else dt
    if isinstance(col_type, Date):
        if isinstance(raw_val, date):
            return raw_val
        return date.fromisoformat(str(raw_val)[:10])
    return str(raw_val)


def create_database_backup(
    actor_user: Optional[User] = None,
    backup_type: str = BackupRecord.TYPE_MANUAL,
    notes: Optional[str] = None,
) -> BackupRecord:
    """
    Create a verified `.zip` database backup archive storing schema structure,
    serialized data across all library modules, and SHA-256 integrity manifest.
    """
    now_utc = datetime.now(timezone.utc)
    stamp = now_utc.strftime("%Y%m%d_%H%M%S_%f")
    prefix = "safety" if backup_type == BackupRecord.TYPE_SAFETY else (
        "scheduled" if backup_type == BackupRecord.TYPE_SCHEDULED else "manual"
    )
    filename = f"slms_backup_{prefix}_{stamp}.zip"
    dest_path = resolve_safe_backup_path(filename)

    actor_name = actor_user.full_name if actor_user else "System Scheduler"
    actor_id = actor_user.id if actor_user else None

    try:
        table_data: dict[str, list[dict[str, Any]]] = {}
        row_counts: dict[str, int] = {}
        schema_meta: dict[str, list[dict[str, str]]] = {}
        total_records = 0

        for model_cls in BACKUP_MODELS:
            tbl = model_cls.__table__
            tbl_name = tbl.name
            cols = list(tbl.columns)
            schema_meta[tbl_name] = [
                {"name": c.name, "type": str(c.type), "nullable": str(bool(c.nullable))}
                for c in cols
            ]

            rows_serialized = []
            for obj in db.session.query(model_cls).order_by(cols[0].asc()).all():
                row_dict = {c.name: _serialize_value(getattr(obj, c.name)) for c in cols}
                rows_serialized.append(row_dict)

            table_data[tbl_name] = rows_serialized
            row_counts[tbl_name] = len(rows_serialized)
            total_records += len(rows_serialized)

        data_bytes = json.dumps(table_data, indent=2, ensure_ascii=False).encode("utf-8")
        schema_bytes = json.dumps(schema_meta, indent=2).encode("utf-8")
        checksum = hashlib.sha256(data_bytes).hexdigest()

        alembic_rev = None
        if "alembic_version" in inspect(db.engine).get_table_names():
            row = db.session.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).first()
            alembic_rev = row[0] if row else None

        manifest = {
            "format": BACKUP_FORMAT_VERSION,
            "created_at_utc": now_utc.isoformat(),
            "backup_type": backup_type,
            "created_by": actor_name,
            "alembic_revision": alembic_rev,
            "checksum_sha256": checksum,
            "tables_count": len(BACKUP_MODELS),
            "total_records": total_records,
            "row_counts": row_counts,
        }
        manifest_bytes = json.dumps(manifest, indent=2).encode("utf-8")

        with zipfile.ZipFile(dest_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", manifest_bytes)
            zf.writestr("schema.json", schema_bytes)
            zf.writestr("data.json", data_bytes)

        # Verify archive readability & size right after write
        if not os.path.isfile(dest_path):
            raise BackupError("Backup archive could not be verified on disk.")
        file_size = os.path.getsize(dest_path)

        record = BackupRecord(
            filename=filename,
            backup_type=backup_type,
            status=BackupRecord.STATUS_SUCCESS,
            file_size_bytes=file_size,
            checksum_sha256=checksum,
            total_records=total_records,
            tables_count=len(BACKUP_MODELS),
            notes=(notes or "")[:255] or None,
            created_by_user_id=actor_id,
            created_by_name=actor_name[:100],
        )
        db.session.add(record)

        record_activity(
            action=ActivityLog.ACTION_BACKUP_CREATED,
            description=(
                f"Created {backup_type.lower()} backup '{filename}' "
                f"({total_records} records across {len(BACKUP_MODELS)} tables)."
            ),
            user=actor_user,
            actor_name=actor_name,
            actor_email=actor_user.email if actor_user else "system@slms.local",
            role=actor_user.role if actor_user else "SYSTEM",
            status=ActivityLog.STATUS_SUCCESS,
            related_record_type="BackupRecord",
            related_record_id=None,
            commit=False,
        )
        db.session.commit()
        return record
    except Exception as exc:
        db.session.rollback()
        if os.path.isfile(dest_path):
            try:
                os.remove(dest_path)
            except OSError:
                pass
        failed_rec = BackupRecord(
            filename=filename,
            backup_type=backup_type,
            status=BackupRecord.STATUS_FAILED,
            file_size_bytes=0,
            notes=f"Failed: {type(exc).__name__}"[:255],
            created_by_user_id=actor_id,
            created_by_name=actor_name[:100],
        )
        db.session.add(failed_rec)
        db.session.commit()
        raise BackupError(f"Backup creation failed: {exc}") from exc


def validate_backup_archive(raw_bytes: bytes) -> dict[str, Any]:
    """
    Strictly inspect and validate an uploaded or saved SLMS backup archive:
    verifies ZIP validity, manifest format, SHA-256 data checksum, required tables,
    and presence of at least one active administrator account.
    """
    if not raw_bytes:
        raise BackupError("Backup file is empty.")
    if len(raw_bytes) > MAX_RESTORE_UPLOAD_BYTES:
        raise BackupError("Backup archive exceeds the 16 MB safety limit.")

    buf = BytesIO(raw_bytes)
    if not zipfile.is_zipfile(buf):
        raise BackupError("Invalid backup file format: expected a valid SLMS `.zip` backup archive.")

    buf.seek(0)
    try:
        with zipfile.ZipFile(buf, mode="r") as zf:
            names = set(zf.namelist())
            for req in ("manifest.json", "schema.json", "data.json"):
                if req not in names:
                    raise BackupError(f"Invalid backup archive: missing '{req}'.")

            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            schema_meta = json.loads(zf.read("schema.json").decode("utf-8"))
            data_bytes = zf.read("data.json")
            data_payload = json.loads(data_bytes.decode("utf-8"))
    except (zipfile.BadZipFile, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BackupError("Corrupted or unreadable backup archive contents.") from exc

    if not isinstance(manifest, dict) or manifest.get("format") != BACKUP_FORMAT_VERSION:
        raise BackupError("Unsupported or invalid backup manifest format.")
    if not isinstance(schema_meta, dict) or not isinstance(data_payload, dict):
        raise BackupError("Malformed backup structure metadata.")

    expected_sha = manifest.get("checksum_sha256", "")
    actual_sha = hashlib.sha256(data_bytes).hexdigest()
    if not expected_sha or expected_sha != actual_sha:
        raise BackupError("Backup integrity verification failed: SHA-256 checksum mismatch.")

    for tbl in REQUIRED_RESTORE_TABLES:
        if tbl not in data_payload or not isinstance(data_payload[tbl], list):
            raise BackupError(f"Backup archive is missing required table data: '{tbl}'.")

    users_rows = data_payload.get("users", [])
    has_active_admin = any(
        isinstance(u, dict)
        and u.get("role") == User.ROLE_ADMIN
        and bool(u.get("is_active", True))
        and bool(u.get("password_hash"))
        for u in users_rows
    )
    if not has_active_admin:
        raise BackupError("Backup rejected: archive must contain at least one active Administrator account.")

    return {
        "manifest": manifest,
        "schema": schema_meta,
        "data": data_payload,
        "checksum": actual_sha,
    }


def restore_database_from_archive(
    raw_bytes: bytes,
    admin_user: User,
    confirm_explicit: bool,
    source_label: str = "uploaded archive",
) -> dict[str, Any]:
    """
    Controlled database restoration workflow:
    1. Requires Admin user and explicit confirmation.
    2. Validates backup file format and SHA-256 checksum before altering live data.
    3. Creates a verified safety backup before restoration.
    4. Atomically restores tables inside a single database transaction with rollback protection.
    """
    if not admin_user or admin_user.role != User.ROLE_ADMIN:
        raise PermissionError("Only Administrators may restore the database.")
    if not confirm_explicit:
        raise BackupError("Explicit confirmation is required before database restoration.")

    validated = validate_backup_archive(raw_bytes)
    payload_data = validated["data"]

    # Always create a verified pre-restore safety backup first
    safety_backup = create_database_backup(
        actor_user=admin_user,
        backup_type=BackupRecord.TYPE_SAFETY,
        notes=f"Auto safety backup before restoring from {source_label}"[:255],
    )

    restored_counts: dict[str, int] = {}
    try:
        # Clear restored tables in reverse dependency order (children first)
        for model_cls in reversed(BACKUP_MODELS):
            db.session.query(model_cls).delete(synchronize_session=False)
        db.session.flush()

        # Re-insert tables in topological parent-first order
        for model_cls in BACKUP_MODELS:
            tbl = model_cls.__table__
            tbl_name = tbl.name
            rows = payload_data.get(tbl_name, [])
            cols_by_name = {c.name: c for c in tbl.columns}
            restored_counts[tbl_name] = 0

            for row in rows:
                if not isinstance(row, dict):
                    continue
                kwargs = {}
                for col_name, col_obj in cols_by_name.items():
                    if col_name in row:
                        kwargs[col_name] = _deserialize_column_value(col_obj, row[col_name])
                if kwargs:
                    db.session.add(model_cls(**kwargs))
                    restored_counts[tbl_name] += 1

        db.session.flush()

        # Re-synchronize SQLite autoincrement sequence if present
        if db.engine.dialect.name == "sqlite":
            seq_exists = db.session.execute(
                text("SELECT name FROM sqlite_master WHERE type='table' AND name='sqlite_sequence'")
            ).first()
            if seq_exists:
                for model_cls in BACKUP_MODELS:
                    tname = model_cls.__table__.name
                    max_id = db.session.execute(text(f"SELECT COALESCE(MAX(id), 0) FROM {tname}")).scalar() or 0
                    db.session.execute(
                        text("DELETE FROM sqlite_sequence WHERE name = :tname"),
                        {"tname": tname},
                    )
                    if max_id > 0:
                        db.session.execute(
                            text("INSERT INTO sqlite_sequence (name, seq) VALUES (:tname, :seq)"),
                            {"tname": tname, "seq": int(max_id)},
                        )

        record_activity(
            action=ActivityLog.ACTION_DATABASE_RESTORED,
            description=(
                f"Restored database from {source_label} "
                f"(safety backup: {safety_backup.filename}, total rows: {sum(restored_counts.values())})."
            ),
            user=admin_user,
            status=ActivityLog.STATUS_SUCCESS,
            related_record_type="BackupRecord",
            related_record_id=safety_backup.id,
            commit=False,
        )
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        raise BackupError(f"Database restoration aborted safely (rolled back): {exc}") from exc

    return {
        "safety_backup": safety_backup,
        "restored_counts": restored_counts,
        "total_restored": sum(restored_counts.values()),
    }


def apply_backup_retention(retention_count: int) -> int:
    """Prune excess oldest SCHEDULED backups while keeping manual & safety backups safe."""
    keep_n = max(1, min(50, int(retention_count)))
    scheduled = (
        BackupRecord.query.filter_by(
            backup_type=BackupRecord.TYPE_SCHEDULED,
            status=BackupRecord.STATUS_SUCCESS,
        )
        .order_by(BackupRecord.created_at.desc(), BackupRecord.id.desc())
        .all()
    )
    removed = 0
    for stale in scheduled[keep_n:]:
        try:
            fpath = resolve_safe_backup_path(stale.filename)
            if os.path.isfile(fpath):
                os.remove(fpath)
        except (BackupError, OSError):
            pass
        db.session.delete(stale)
        removed += 1
    if removed:
        db.session.commit()
    return removed


def run_scheduled_backup_if_due(force: bool = False) -> dict[str, Any]:
    """
    Execute a scheduled backup if auto-backup is enabled and interval elapsed (or `force=True`).
    Designed for invocation via `flask run-scheduled-backup` in Task Scheduler / cron.
    """
    settings = BackupScheduleSetting.get_settings()
    now_utc = datetime.now(timezone.utc)

    if not settings.is_enabled and not force:
        return {"ran": False, "reason": "Scheduled backups are disabled."}

    interval_hours = {
        BackupScheduleSetting.FREQ_HOURLY: 1,
        BackupScheduleSetting.FREQ_DAILY: 24,
        BackupScheduleSetting.FREQ_WEEKLY: 168,
    }.get(settings.frequency, 24)

    if not force and settings.last_run_at:
        last_dt = settings.last_run_at
        if last_dt.tzinfo is None:
            last_dt = last_dt.replace(tzinfo=timezone.utc)
        if now_utc - last_dt < timedelta(hours=interval_hours):
            return {"ran": False, "reason": "Next scheduled backup window has not elapsed yet."}

    try:
        rec = create_database_backup(
            actor_user=None,
            backup_type=BackupRecord.TYPE_SCHEDULED,
            notes=f"Scheduled ({settings.frequency}) automatic backup",
        )
        pruned = apply_backup_retention(settings.retention_count)
        settings.last_run_at = now_utc
        settings.last_status = "SUCCESS"
        settings.last_error = None
        db.session.commit()
        return {"ran": True, "record": rec, "pruned_count": pruned}
    except Exception as exc:
        db.session.rollback()
        settings = BackupScheduleSetting.get_settings()
        settings.last_run_at = now_utc
        settings.last_status = "FAILED"
        settings.last_error = str(exc)[:255]
        db.session.commit()
        return {"ran": True, "error": str(exc)}


def update_backup_schedule_settings(
    admin_user: User,
    is_enabled: bool,
    frequency: str,
    retention_count: int,
) -> BackupScheduleSetting:
    """Validate and save scheduled backup configuration."""
    freq = (frequency or BackupScheduleSetting.FREQ_DAILY).strip().upper()
    if freq not in BackupScheduleSetting.ALLOWED_FREQUENCIES:
        raise BackupError("Frequency must be HOURLY, DAILY, or WEEKLY.")
    try:
        ret = int(retention_count)
    except (TypeError, ValueError) as exc:
        raise BackupError("Retention count must be an integer between 1 and 50.") from exc
    if ret < 1 or ret > 50:
        raise BackupError("Retention count must be between 1 and 50 backups.")

    settings = BackupScheduleSetting.get_settings()
    settings.is_enabled = bool(is_enabled)
    settings.frequency = freq
    settings.retention_count = ret
    settings.updated_by_user_id = admin_user.id if admin_user else None
    db.session.commit()
    return settings


# ── Safe CSV Data Exports ─────────────────────────────────────────────────


def _csv_safe_cell(val: Any) -> str:
    """Prevent spreadsheet CSV formula injection on string cells."""
    s = "" if val is None else str(val)
    if s and s[0] in ("=", "+", "@", "\t", "\r"):
        return "'" + s
    if s.startswith("-") and not re.match(r"^-\d+(\.\d+)?$", s):
        return "'" + s
    return s


def generate_csv_export(dataset_key: str, admin_user: User) -> tuple[BytesIO, str, int]:
    """
    Generate an authorized Admin CSV export without exposing password hashes or secrets,
    and log the export in both `DataExportLog` and `ActivityLog`.
    """
    key = (dataset_key or "").strip().lower()
    if key not in EXPORT_DATASETS:
        raise BackupError("Unsupported data export type requested.")

    headers: list[str] = []
    rows_out: list[list[Any]] = []

    if key == "students":
        headers = ["Student ID", "Full Name", "Email", "Roll Number", "Department", "Academic Year", "Status", "Created At"]
        students = Student.query.join(User, Student.user_id == User.id).options(joinedload(Student.user)).order_by(Student.id.asc()).all()
        for s in students:
            rows_out.append([
                s.display_student_id,
                s.user.full_name if s.user else "",
                s.user.email if s.user else "",
                s.roll_number,
                s.department,
                s.academic_year,
                "Active" if (s.user and s.user.is_active) else "Inactive",
                s.user.created_at.strftime("%Y-%m-%d %H:%M UTC") if s.user and s.user.created_at else "",
            ])
    elif key == "librarians":
        headers = ["User ID", "Staff ID", "Full Name", "Email", "Department", "Phone", "Status", "Created At"]
        libs = (
            User.query.options(joinedload(User.librarian))
            .filter(User.role == User.ROLE_LIBRARIAN)
            .order_by(User.id.asc())
            .all()
        )
        for u in libs:
            prof = u.librarian
            rows_out.append([
                u.id,
                prof.display_staff_id if prof else f"LIB-{u.id:04d}",
                u.full_name,
                u.email,
                prof.department if prof else "",
                prof.phone_number if prof else "",
                "Active" if u.is_active else "Inactive",
                u.created_at.strftime("%Y-%m-%d %H:%M UTC") if u.created_at else "",
            ])
    elif key == "books":
        headers = ["Book ID", "Title", "ISBN", "Author", "Publisher", "Category", "Year", "Total Copies", "Available Copies"]
        books = Book.query.options(joinedload(Book.category)).order_by(Book.id.asc()).all()
        for b in books:
            rows_out.append([
                b.id,
                b.title,
                b.isbn,
                b.author,
                b.publisher,
                b.category.name if b.category else "General",
                b.publication_year,
                b.total_copies,
                b.available_copies,
            ])
    elif key == "borrowing":
        headers = ["Transaction Code", "Student ID", "Student Name", "Book Title", "ISBN", "Issue Date", "Due Date", "Return Date", "Status", "Fine Amount"]
        issues = (
            BookIssue.query.options(joinedload(BookIssue.student).joinedload(Student.user), joinedload(BookIssue.book))
            .order_by(BookIssue.id.desc())
            .all()
        )
        for tx in issues:
            rows_out.append([
                tx.transaction_code,
                tx.student.display_student_id if tx.student else "",
                tx.student.user.full_name if tx.student and tx.student.user else "",
                tx.book.title if tx.book else "",
                tx.book.isbn if tx.book else "",
                tx.issue_date.isoformat() if tx.issue_date else "",
                tx.due_date.isoformat() if tx.due_date else "",
                tx.return_date.isoformat() if tx.return_date else "",
                tx.effective_status(),
                f"{tx.computed_fine():.2f}",
            ])
    elif key == "fines":
        headers = ["Receipt Number", "Transaction Code", "Student ID", "Amount Paid", "Payment Method", "Paid At", "Notes"]
        pays = (
            FinePayment.query.options(joinedload(FinePayment.issue), joinedload(FinePayment.student))
            .order_by(FinePayment.id.desc())
            .all()
        )
        for p in pays:
            rows_out.append([
                p.receipt_number,
                p.issue.transaction_code if p.issue else "",
                p.student.display_student_id if p.student else "",
                f"{p.amount_decimal:.2f}",
                p.payment_method,
                p.paid_at.strftime("%Y-%m-%d %H:%M UTC") if p.paid_at else "",
                p.notes or "",
            ])
    else:  # analytics
        headers = ["Metric", "Value"]
        metrics = get_advanced_overview_metrics()
        for k_name, v_val in metrics.items():
            rows_out.append([k_name.replace("_", " ").title(), v_val])

    sio = StringIO()
    writer = csv.writer(sio)
    writer.writerow(headers)
    for row in rows_out:
        writer.writerow([_csv_safe_cell(cell) for cell in row])

    buf = BytesIO(sio.getvalue().encode("utf-8-sig"))
    buf.seek(0)

    export_log = DataExportLog(
        export_type=key,
        file_format="CSV",
        row_count=len(rows_out),
        exported_by_user_id=admin_user.id if admin_user else None,
        exported_by_name=admin_user.full_name if admin_user else "Admin",
    )
    db.session.add(export_log)
    record_activity(
        action=ActivityLog.ACTION_DATA_EXPORTED,
        description=f"Exported {key} dataset to CSV ({len(rows_out)} rows).",
        user=admin_user,
        status=ActivityLog.STATUS_SUCCESS,
        related_record_type="DataExportLog",
        commit=False,
    )
    db.session.commit()

    filename = f"slms_{key}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.csv"
    return buf, filename, len(rows_out)


def get_data_management_overview() -> dict[str, Any]:
    """Gather safe database table counts, backup history, schedule settings, and export history."""
    last_success = (
        BackupRecord.query.filter_by(status=BackupRecord.STATUS_SUCCESS)
        .order_by(BackupRecord.created_at.desc(), BackupRecord.id.desc())
        .first()
    )
    backups = (
        BackupRecord.query.order_by(BackupRecord.created_at.desc(), BackupRecord.id.desc())
        .limit(20)
        .all()
    )
    exports = (
        DataExportLog.query.order_by(DataExportLog.created_at.desc(), DataExportLog.id.desc())
        .limit(15)
        .all()
    )
    schedule = BackupScheduleSetting.get_settings()
    health = get_system_health_status()

    table_counts = [
        {"name": model_cls.__table__.name, "count": db.session.query(func.count()).select_from(model_cls).scalar() or 0}
        for model_cls in BACKUP_MODELS
    ]

    return {
        "last_successful_backup": last_success,
        "backups": backups,
        "exports": exports,
        "schedule": schedule,
        "health": health,
        "table_counts": table_counts,
        "export_datasets": EXPORT_DATASETS,
    }
