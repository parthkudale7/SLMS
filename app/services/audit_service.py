"""
Audit & Activity Logging Service (Phase 3.5).

Provides centralized server-side activity recording, summary metrics,
and filtered/paginated audit log querying.
Never records passwords, password hashes, or session credentials.
"""

from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from flask import current_app
from sqlalchemy import func, or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload

from app import db
from app.models.activity_log import ActivityLog
from app.models.user import User


def record_activity(
    action: str,
    description: str,
    user: Optional[User] = None,
    actor_name: Optional[str] = None,
    actor_email: Optional[str] = None,
    role: Optional[str] = None,
    status: str = ActivityLog.STATUS_SUCCESS,
    related_record_type: Optional[str] = None,
    related_record_id: Optional[int] = None,
    commit: bool = True,
) -> Optional[ActivityLog]:
    """
    Create an immutable ActivityLog record on the server side.
    Pass `commit=False` when embedding inside an existing DB transaction.
    """
    resolved_name = (
        actor_name
        or (user.full_name if user else None)
        or "Unknown User"
    )[:100]
    resolved_email = (
        actor_email
        or (user.email if user else None)
        or "unknown"
    ).strip().lower()[:120]
    resolved_role = (
        role
        or (user.role if user else None)
        or "GUEST"
    )[:20]

    entry = ActivityLog(
        user_id=user.id if user else None,
        actor_name=resolved_name,
        actor_email=resolved_email,
        action=action[:64],
        description=description[:255],
        role=resolved_role,
        status=status[:20],
        related_record_type=related_record_type[:50] if related_record_type else None,
        related_record_id=related_record_id,
    )

    try:
        db.session.add(entry)
        if commit:
            db.session.commit()
        return entry
    except SQLAlchemyError as exc:
        if commit:
            db.session.rollback()
        if current_app:
            current_app.logger.error("Failed to record activity log (%s): %s", action, type(exc).__name__)
        return None


def get_audit_summary_counts() -> Dict[str, int]:
    """Return real database summary metrics for the Activity Logs Dashboard."""
    now_utc = datetime.now(timezone.utc)
    today_start = datetime.combine(now_utc.date(), time.min)
    thirty_days_ago = now_utc - timedelta(days=30)

    total = db.session.query(func.count(ActivityLog.id)).scalar() or 0
    todays = (
        db.session.query(func.count(ActivityLog.id))
        .filter(ActivityLog.created_at >= today_start)
        .scalar()
        or 0
    )
    successful_logins = (
        db.session.query(func.count(ActivityLog.id))
        .filter(
            ActivityLog.action == ActivityLog.ACTION_LOGIN_SUCCESS,
            ActivityLog.status == ActivityLog.STATUS_SUCCESS,
        )
        .scalar()
        or 0
    )
    recent_account_changes = (
        db.session.query(func.count(ActivityLog.id))
        .filter(
            ActivityLog.action.in_(ActivityLog.ACCOUNT_CHANGE_ACTIONS),
            ActivityLog.created_at >= thirty_days_ago,
        )
        .scalar()
        or 0
    )

    return {
        "total": int(total),
        "today": int(todays),
        "successful_logins": int(successful_logins),
        "recent_account_changes": int(recent_account_changes),
    }


def get_audit_filter_options() -> Dict[str, Any]:
    """Return filter options for Role and Activity Type dropdowns."""
    roles = ["ADMIN", "LIBRARIAN", "STUDENT", "GUEST"]
    action_choices = [
        {"value": key, "label": label}
        for key, label in ActivityLog.ACTION_LABELS.items()
    ]
    return {
        "roles": roles,
        "actions": action_choices,
    }


def _parse_filter_date(raw: str) -> Tuple[Optional[date], bool]:
    """Parse YYYY-MM-DD date string; return (date_obj, is_valid)."""
    cleaned = (raw or "").strip()
    if not cleaned:
        return None, True
    try:
        return datetime.strptime(cleaned, "%Y-%m-%d").date(), True
    except ValueError:
        return None, False


def search_activity_logs_paginated(
    search_query: str = "",
    role: str = "",
    action_type: str = "",
    date_from: str = "",
    date_to: str = "",
    status: str = "",
    sort_by: str = "newest",
    page: int = 1,
    per_page: int = 15,
):
    """
    Search and filter activity logs on the backend with pagination.
    Returns (pagination, date_error_message).
    """
    query = ActivityLog.query.options(joinedload(ActivityLog.user))

    cleaned_q = (search_query or "").strip()
    if cleaned_q:
        pattern = f"%{cleaned_q}%"
        conditions = [
            ActivityLog.actor_name.ilike(pattern),
            ActivityLog.actor_email.ilike(pattern),
            ActivityLog.description.ilike(pattern),
        ]
        if cleaned_q.isdigit():
            conditions.append(ActivityLog.id == int(cleaned_q))
        query = query.filter(or_(*conditions))

    cleaned_role = (role or "").strip().upper()
    if cleaned_role in ("ADMIN", "LIBRARIAN", "STUDENT", "GUEST"):
        query = query.filter(ActivityLog.role == cleaned_role)

    cleaned_action = (action_type or "").strip().upper()
    if cleaned_action and cleaned_action in ActivityLog.ACTION_LABELS:
        query = query.filter(ActivityLog.action == cleaned_action)

    cleaned_status = (status or "").strip().upper()
    if cleaned_status in (ActivityLog.STATUS_SUCCESS, ActivityLog.STATUS_FAILED):
        query = query.filter(ActivityLog.status == cleaned_status)

    date_error = None
    start_date, start_ok = _parse_filter_date(date_from)
    end_date, end_ok = _parse_filter_date(date_to)
    if not start_ok or not end_ok:
        date_error = "Invalid date filter ignored. Please use YYYY-MM-DD format."
    else:
        if start_date:
            query = query.filter(
                ActivityLog.created_at >= datetime.combine(start_date, time.min)
            )
        if end_date:
            query = query.filter(
                ActivityLog.created_at <= datetime.combine(end_date, time.max)
            )

    sort_key = (sort_by or "newest").strip().lower()
    if sort_key == "oldest":
        query = query.order_by(ActivityLog.created_at.asc(), ActivityLog.id.asc())
    elif sort_key == "action_asc":
        query = query.order_by(ActivityLog.action.asc(), ActivityLog.created_at.desc())
    elif sort_key == "role_asc":
        query = query.order_by(ActivityLog.role.asc(), ActivityLog.created_at.desc())
    else:
        query = query.order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())

    safe_per_page = min(max(1, int(per_page or 15)), 50)
    pagination = query.paginate(page=max(1, page), per_page=safe_per_page, error_out=False)
    return pagination, date_error
