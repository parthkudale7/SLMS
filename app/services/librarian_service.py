"""
Librarian Management Backend Service (Phase 3.4).

Handles server-side search, filtering, sorting, pagination, summary counts,
and safe operational activity inspection for librarian accounts.
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from sqlalchemy import func, inspect, or_
from sqlalchemy.orm import joinedload

from app import db
from app.models.librarian import Librarian
from app.models.user import User
from app.services.analytics import _resolve_issue_table


def get_librarian_summary_counts() -> Dict[str, int]:
    """Return total, active, inactive, and recently added (30d) librarian counts."""
    base = User.query.filter(User.role == User.ROLE_LIBRARIAN)
    total = base.with_entities(func.count(User.id)).scalar() or 0
    active = (
        base.filter(User.is_active.is_(True))
        .with_entities(func.count(User.id))
        .scalar()
        or 0
    )
    inactive = (
        base.filter(User.is_active.is_(False))
        .with_entities(func.count(User.id))
        .scalar()
        or 0
    )

    cutoff = datetime.now(timezone.utc) - timedelta(days=30)
    recently_added = (
        base.filter(User.created_at >= cutoff)
        .with_entities(func.count(User.id))
        .scalar()
        or 0
    )

    return {
        "total": int(total),
        "active": int(active),
        "inactive": int(inactive),
        "recently_added": int(recently_added),
    }


def get_recently_added_librarians(limit: int = 3) -> List[User]:
    """Return the most recently created librarian accounts."""
    return (
        User.query.options(joinedload(User.librarian))
        .filter(User.role == User.ROLE_LIBRARIAN)
        .order_by(User.created_at.desc(), User.id.desc())
        .limit(limit)
        .all()
    )


def get_librarian_filter_options() -> Dict[str, List[str]]:
    """Fetch distinct departments from librarians table for dropdown filter."""
    rows = (
        db.session.query(Librarian.department)
        .distinct()
        .order_by(Librarian.department.asc())
        .all()
    )
    departments = [row[0] for row in rows if row[0]]
    return {"departments": departments}


def search_librarians_paginated(
    search_query: str = "",
    department: str = "",
    status: str = "",
    sort_by: str = "newest",
    page: int = 1,
    per_page: int = 10,
):
    """
    Search, filter, sort, and paginate librarian accounts on the server.
    Uses LEFT OUTER JOIN so CLI-created librarians without a profile row still appear.
    """
    query = (
        User.query.outerjoin(Librarian, User.id == Librarian.user_id)
        .options(joinedload(User.librarian))
        .filter(User.role == User.ROLE_LIBRARIAN)
    )

    cleaned_q = (search_query or "").strip()
    if cleaned_q:
        pattern = f"%{cleaned_q}%"
        conditions = [
            User.full_name.ilike(pattern),
            User.email.ilike(pattern),
            Librarian.staff_id.ilike(pattern),
        ]
        if cleaned_q.isdigit():
            conditions.append(User.id == int(cleaned_q))
        elif cleaned_q.upper().startswith("LIB-") and cleaned_q[4:].isdigit():
            conditions.append(User.id == int(cleaned_q[4:]))
        query = query.filter(or_(*conditions))

    cleaned_dept = (department or "").strip()
    if cleaned_dept:
        query = query.filter(Librarian.department == cleaned_dept)

    cleaned_status = (status or "").strip().lower()
    if cleaned_status == "active":
        query = query.filter(User.is_active.is_(True))
    elif cleaned_status == "inactive":
        query = query.filter(User.is_active.is_(False))

    if sort_by == "oldest":
        query = query.order_by(User.created_at.asc(), User.id.asc())
    elif sort_by == "name_asc":
        query = query.order_by(User.full_name.asc())
    elif sort_by == "name_desc":
        query = query.order_by(User.full_name.desc())
    elif sort_by == "staff_id":
        query = query.order_by(Librarian.staff_id.asc(), User.id.asc())
    else:
        query = query.order_by(User.created_at.desc(), User.id.desc())

    return query.paginate(page=page, per_page=per_page, error_out=False)


def get_librarian_activity_summary(user: User) -> Dict[str, Any]:
    """
    Check if circulation/inventory modules exist for operational activity.
    Returns honest 'Not Available Yet' state when Issue & Return is absent.
    """
    existing_tables = set(inspect(db.engine).get_table_names())
    issue_table = _resolve_issue_table(existing_tables)

    return {
        "circulation_available": issue_table is not None,
        "account_created": user.created_at,
        "last_updated": user.updated_at,
        "is_active": user.is_active,
    }
