"""
Admin System Intelligence, Analytics, Health & Dashboard Customization Service (Phase 10).

All KPIs, analytics charts, performance observations, health diagnostics, and audit lists
are queried strictly from live SQLAlchemy database tables and strictly guarded by ADMIN RBAC.
No server secrets, environment variables, passwords, or unnecessary student PII are exposed.
"""

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
import json
import time as time_mod
from typing import Any, Optional

from sqlalchemy import func, inspect, text
from sqlalchemy.orm import joinedload

from app import db
from app.models.activity_log import ActivityLog
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.category import Category
from app.models.dashboard_preference import (
    ALLOWED_PRESETS,
    DEFAULT_WIDGET_ORDER,
    AdminDashboardPreference,
)
from app.models.fine_payment import FinePayment
from app.models.library_rule import LibraryRule
from app.models.student import Student
from app.models.user import User
from app.services.circulation_service import sync_overdue_statuses


ADMIN_DATE_PRESETS = {
    "7d": "Last 7 Days",
    "30d": "Last 30 Days",
    "6m": "Last 6 Months",
    "year": "This Year",
    "custom": "Custom Date Range",
}


def _shift_month(year: int, month: int, offset: int) -> tuple[int, int]:
    total = (year * 12 + (month - 1)) + offset
    return total // 12, (total % 12) + 1


def resolve_admin_date_range(
    preset: str = "6m",
    date_from_raw: str = "",
    date_to_raw: str = "",
    as_of: Optional[date] = None,
) -> dict[str, Any]:
    """Validate and resolve Admin analytics date-range parameters."""
    today = as_of or date.today()
    cleaned_preset = (preset or "6m").strip().lower()

    if cleaned_preset not in ADMIN_DATE_PRESETS:
        if date_from_raw or date_to_raw:
            cleaned_preset = "custom"
        else:
            yr, mo = _shift_month(today.year, today.month, -5)
            return {
                "valid": False,
                "error": "Invalid date filter preset selected.",
                "preset": "6m",
                "label": ADMIN_DATE_PRESETS["6m"],
                "date_from": date(yr, mo, 1),
                "date_to": today,
            }

    if cleaned_preset == "7d":
        start_dt = today - timedelta(days=6)
        end_dt = today
    elif cleaned_preset == "30d":
        start_dt = today - timedelta(days=29)
        end_dt = today
    elif cleaned_preset == "6m":
        yr, mo = _shift_month(today.year, today.month, -5)
        start_dt = date(yr, mo, 1)
        end_dt = today
    elif cleaned_preset == "year":
        start_dt = date(today.year, 1, 1)
        end_dt = today
    else:
        raw_from = (date_from_raw or "").strip()
        raw_to = (date_to_raw or "").strip()
        if not raw_from or not raw_to:
            yr, mo = _shift_month(today.year, today.month, -5)
            return {
                "valid": False,
                "error": "Custom date range requires both Start Date and End Date.",
                "preset": "custom",
                "label": ADMIN_DATE_PRESETS["custom"],
                "date_from": date(yr, mo, 1),
                "date_to": today,
            }
        try:
            start_dt = datetime.strptime(raw_from, "%Y-%m-%d").date()
            end_dt = datetime.strptime(raw_to, "%Y-%m-%d").date()
        except ValueError:
            yr, mo = _shift_month(today.year, today.month, -5)
            return {
                "valid": False,
                "error": "Custom dates must be valid YYYY-MM-DD values.",
                "preset": "custom",
                "label": ADMIN_DATE_PRESETS["custom"],
                "date_from": date(yr, mo, 1),
                "date_to": today,
            }
        if start_dt > end_dt:
            yr, mo = _shift_month(today.year, today.month, -5)
            return {
                "valid": False,
                "error": "Start Date cannot be later than End Date.",
                "preset": "custom",
                "label": ADMIN_DATE_PRESETS["custom"],
                "date_from": date(yr, mo, 1),
                "date_to": today,
            }

    return {
        "valid": True,
        "error": None,
        "preset": cleaned_preset,
        "label": ADMIN_DATE_PRESETS[cleaned_preset],
        "date_from": start_dt,
        "date_to": end_dt,
        "date_from_iso": start_dt.isoformat(),
        "date_to_iso": end_dt.isoformat(),
        "display_range": f"{start_dt.strftime('%b %d, %Y')} – {end_dt.strftime('%b %d, %Y')}",
    }


def _build_time_buckets(start_dt: date, end_dt: date) -> tuple[str, list[tuple[str, str]]]:
    """
    Build ordered time buckets across `[start_dt, end_dt]`:
    - Daily buckets (`YYYY-MM-DD`) for windows <= 31 days
    - Monthly buckets (`YYYY-MM`) for multi-month windows
    """
    span_days = (end_dt - start_dt).days + 1
    if span_days <= 31:
        buckets = []
        cursor = start_dt
        while cursor <= end_dt:
            buckets.append((cursor.isoformat(), cursor.strftime("%b %d")))
            cursor += timedelta(days=1)
        return "day", buckets

    buckets = []
    cur_yr, cur_mo = start_dt.year, start_dt.month
    while (cur_yr, cur_mo) <= (end_dt.year, end_dt.month):
        d = date(cur_yr, cur_mo, 1)
        buckets.append((d.strftime("%Y-%m"), d.strftime("%b %Y")))
        cur_yr, cur_mo = _shift_month(cur_yr, cur_mo, 1)
    return "month", buckets


def get_advanced_overview_metrics(as_of: Optional[date] = None) -> dict[str, Any]:
    """Query comprehensive system-wide KPIs directly from live database records."""
    today = as_of or date.today()
    sync_overdue_statuses(as_of=today)
    rules = LibraryRule.get_active_rules()

    total_students = db.session.query(func.count(func.distinct(Student.id))).scalar() or 0
    active_students = (
        db.session.query(func.count(func.distinct(Student.id)))
        .join(User, Student.user_id == User.id)
        .filter(User.is_active.is_(True))
        .scalar()
        or 0
    )
    total_librarians = (
        db.session.query(func.count(User.id))
        .filter(User.role == User.ROLE_LIBRARIAN)
        .scalar()
        or 0
    )
    active_librarians = (
        db.session.query(func.count(User.id))
        .filter(User.role == User.ROLE_LIBRARIAN, User.is_active.is_(True))
        .scalar()
        or 0
    )

    total_books = db.session.query(func.count(Book.id)).scalar() or 0
    total_physical_copies = int(db.session.query(func.coalesce(func.sum(Book.total_copies), 0)).scalar() or 0)
    available_copies = int(db.session.query(func.coalesce(func.sum(Book.available_copies), 0)).scalar() or 0)
    total_categories = db.session.query(func.count(Category.id)).scalar() or 0

    active_loans = (
        BookIssue.query.filter(
            BookIssue.return_date.is_(None),
            BookIssue.status != BookIssue.STATUS_RETURNED,
        ).all()
    )
    currently_issued_books = len(active_loans)
    overdue_books = sum(1 for tx in active_loans if tx.effective_status(as_of=today) == BookIssue.STATUS_OVERDUE)

    # Outstanding fines across active overdue loans & returned loans with assessed fines
    candidate_fine_txs = (
        BookIssue.query.filter(
            (BookIssue.status == BookIssue.STATUS_OVERDUE)
            | (BookIssue.due_date < today)
            | (BookIssue.fine_amount > Decimal("0.00"))
        ).all()
    )
    outstanding_fines = Decimal("0.00")
    for tx in candidate_fine_txs:
        outstanding_fines += tx.outstanding_fine(as_of=today, fine_rate=rules.fine_rate_decimal)

    total_fines_collected = Decimal(
        str(db.session.query(func.coalesce(func.sum(FinePayment.amount_paid), 0)).scalar() or 0)
    ).quantize(Decimal("0.01"))

    cutoff_24h = datetime.now(timezone.utc) - timedelta(hours=24)
    recent_activity_24h = (
        db.session.query(func.count(ActivityLog.id))
        .filter(ActivityLog.created_at >= cutoff_24h)
        .scalar()
        or 0
    )
    total_activity_logs = db.session.query(func.count(ActivityLog.id)).scalar() or 0

    return {
        "total_students": int(total_students),
        "active_students": int(active_students),
        "total_librarians": int(total_librarians),
        "active_librarians": int(active_librarians),
        "total_books": int(total_books),
        "total_physical_copies": total_physical_copies,
        "available_copies": available_copies,
        "currently_issued_books": currently_issued_books,
        "overdue_books": overdue_books,
        "outstanding_fines": f"{outstanding_fines.quantize(Decimal('0.01')):.2f}",
        "total_fines_collected": f"{total_fines_collected:.2f}",
        "total_categories": int(total_categories),
        "recent_activity_24h": int(recent_activity_24h),
        "total_activity_logs": int(total_activity_logs),
    }


def get_advanced_analytics_charts(
    start_date: date,
    end_date: date,
    as_of: Optional[date] = None,
) -> dict[str, Any]:
    """Build 8 real database-backed Chart.js datasets filtered by `[start_date, end_date]`."""
    today = as_of or date.today()
    granularity, buckets = _build_time_buckets(start_date, end_date)
    bucket_keys = [k for k, _ in buckets]
    bucket_labels = [lbl for _, lbl in buckets]

    def _bucket_key(d: date) -> str:
        return d.isoformat() if granularity == "day" else d.strftime("%Y-%m")

    # Fetch issues touching `[start_date, end_date]` via issue_date, return_date, or overdue due_date
    issues = (
        BookIssue.query.options(
            joinedload(BookIssue.book).joinedload(Book.category),
            joinedload(BookIssue.student).joinedload(Student.user),
        )
        .filter(
            ((BookIssue.issue_date >= start_date) & (BookIssue.issue_date <= end_date))
            | ((BookIssue.return_date.isnot(None)) & (BookIssue.return_date >= start_date) & (BookIssue.return_date <= end_date))
            | ((BookIssue.due_date >= start_date) & (BookIssue.due_date <= end_date))
        )
        .all()
    )

    issued_series_map: Counter[str] = Counter()
    returned_series_map: Counter[str] = Counter()
    overdue_series_map: Counter[str] = Counter()
    book_borrow_counts: Counter[str] = Counter()
    student_borrow_counts: Counter[str] = Counter()
    category_borrow_counts: Counter[str] = Counter()

    for tx in issues:
        if tx.issue_date and start_date <= tx.issue_date <= end_date:
            issued_series_map[_bucket_key(tx.issue_date)] += 1
            book_title = tx.book.title if tx.book else f"Book #{tx.book_id}"
            book_borrow_counts[book_title] += 1

            cat_name = tx.book.category.name if tx.book and tx.book.category else "General"
            category_borrow_counts[cat_name] += 1

            if tx.student:
                stu_name = tx.student.user.full_name if tx.student.user else "Student"
                stu_label = f"{stu_name} ({tx.student.display_student_id})"
                student_borrow_counts[stu_label] += 1

        if tx.is_returned and tx.return_date and start_date <= tx.return_date <= end_date:
            returned_series_map[_bucket_key(tx.return_date)] += 1

        # Overdue event tracked on due_date within window if returned late or still overdue
        if tx.due_date and start_date <= tx.due_date <= end_date and tx.overdue_days(as_of=today) > 0:
            overdue_series_map[_bucket_key(tx.due_date)] += 1

    # Fine collections in range
    start_dt_utc = datetime.combine(start_date, time.min)
    end_dt_utc = datetime.combine(end_date, time.max)
    payments = (
        FinePayment.query.filter(
            FinePayment.paid_at >= start_dt_utc,
            FinePayment.paid_at <= end_dt_utc,
        ).all()
    )
    fine_series_map: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    for pay in payments:
        if pay.paid_at:
            fine_series_map[_bucket_key(pay.paid_at.date())] += pay.amount_decimal

    # Student registrations in range
    reg_users = (
        User.query.filter(
            User.role == User.ROLE_STUDENT,
            User.created_at >= start_dt_utc,
            User.created_at <= end_dt_utc,
        ).all()
    )
    reg_series_map: Counter[str] = Counter()
    for u in reg_users:
        if u.created_at:
            reg_series_map[_bucket_key(u.created_at.date())] += 1

    # Book inventory distribution across catalog categories
    books = Book.query.options(joinedload(Book.category)).all()
    inv_total_by_cat: Counter[str] = Counter()
    inv_avail_by_cat: Counter[str] = Counter()
    total_avail = 0
    total_copies = 0
    for b in books:
        cname = b.category.name if b.category else "General"
        tot = int(b.total_copies or 0)
        av = int(b.available_copies or 0)
        total_copies += tot
        total_avail += av
        inv_total_by_cat[cname] += tot
        inv_avail_by_cat[cname] += av
    sorted_inv_cats = sorted(inv_total_by_cat.items(), key=lambda kv: (-kv[1], kv[0].lower()))[:7]

    top_books = sorted(book_borrow_counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))[:6]
    top_students = sorted(student_borrow_counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))[:6]
    top_categories = sorted(category_borrow_counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))[:6]

    return {
        "granularity": granularity,
        "issue_return_trends": {
            "labels": bucket_labels,
            "issued": [issued_series_map.get(k, 0) for k in bucket_keys],
            "returned": [returned_series_map.get(k, 0) for k in bucket_keys],
            "total_issued": sum(issued_series_map.values()),
            "total_returned": sum(returned_series_map.values()),
        },
        "most_borrowed_books": {
            "labels": [k for k, _ in top_books],
            "counts": [v for _, v in top_books],
        },
        "most_active_students": {
            "labels": [k for k, _ in top_students],
            "counts": [v for _, v in top_students],
        },
        "most_active_categories": {
            "labels": [k for k, _ in top_categories],
            "counts": [v for _, v in top_categories],
        },
        "overdue_trends": {
            "labels": bucket_labels,
            "counts": [overdue_series_map.get(k, 0) for k in bucket_keys],
            "total": sum(overdue_series_map.values()),
        },
        "fine_collection_trends": {
            "labels": bucket_labels,
            "amounts": [float(fine_series_map.get(k, Decimal("0.00"))) for k in bucket_keys],
            "total": f"{sum(fine_series_map.values(), Decimal('0.00')):.2f}",
        },
        "registration_trends": {
            "labels": bucket_labels,
            "counts": [reg_series_map.get(k, 0) for k in bucket_keys],
            "total": sum(reg_series_map.values()),
        },
        "inventory_distribution": {
            "available_copies": total_avail,
            "issued_copies": max(0, total_copies - total_avail),
            "category_labels": [k for k, _ in sorted_inv_cats],
            "category_total_copies": [inv_total_by_cat[k] for k, _ in sorted_inv_cats],
            "category_available_copies": [inv_avail_by_cat[k] for k, _ in sorted_inv_cats],
        },
    }


def compute_library_performance_insights(as_of: Optional[date] = None) -> list[dict[str, Any]]:
    """
    Derive factual library performance observations strictly from database history,
    explicitly labeling calculated facts separately from trend projections.
    """
    today = as_of or date.today()
    insights: list[dict[str, Any]] = []

    books = Book.query.options(joinedload(Book.category)).all()
    all_issues = BookIssue.query.options(joinedload(BookIssue.book).joinedload(Book.category)).all()

    # 1. High-borrowing category observation
    cat_counts: Counter[str] = Counter()
    book_counts: Counter[int] = Counter()
    for tx in all_issues:
        book_counts[tx.book_id] += 1
        if tx.book and tx.book.category:
            cat_counts[tx.book.category.name] += 1

    if cat_counts:
        top_cat, top_cat_cnt = sorted(cat_counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))[0]
        share_pct = int(round((top_cat_cnt / float(len(all_issues))) * 100))
        insights.append(
            {
                "kind": "Calculated Observation",
                "badge_class": "primary",
                "title": f"Top Borrowing Category: {top_cat}",
                "detail": f"{top_cat} accounts for {top_cat_cnt} of {len(all_issues)} total loan(s) ({share_pct}% share).",
            }
        )
    else:
        insights.append(
            {
                "kind": "Calculated Observation",
                "badge_class": "secondary",
                "title": "No Borrowing History Recorded Yet",
                "detail": "Category demand insights will populate automatically once books are issued.",
            }
        )

    # 2. Low-circulation books observation
    if books:
        unborrowed = [b for b in books if book_counts.get(b.id, 0) == 0 and (b.total_copies or 0) > 0]
        if unborrowed:
            sample = ", ".join(b.title for b in unborrowed[:3])
            insights.append(
                {
                    "kind": "Calculated Observation",
                    "badge_class": "info",
                    "title": f"Low-Circulation Titles ({len(unborrowed)} with 0 borrows)",
                    "detail": f"Titles in stock with zero recorded borrows include: {sample}.",
                }
            )
        else:
            lowest_book = min(books, key=lambda b: (book_counts.get(b.id, 0), b.title.lower()))
            insights.append(
                {
                    "kind": "Calculated Observation",
                    "badge_class": "info",
                    "title": f"Lowest Circulation Title: {lowest_book.title}",
                    "detail": f"Borrowed {book_counts.get(lowest_book.id, 0)} time(s) overall.",
                }
            )

    # 3. Recent vs prior 30-day borrowing activity & overdue change
    cur_start = today - timedelta(days=29)
    prev_end = cur_start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=29)

    cur_borrows = sum(1 for tx in all_issues if tx.issue_date and cur_start <= tx.issue_date <= today)
    prev_borrows = sum(1 for tx in all_issues if tx.issue_date and prev_start <= tx.issue_date <= prev_end)
    borrow_delta = cur_borrows - prev_borrows
    if cur_borrows > 0 or prev_borrows > 0:
        trend_word = "increased" if borrow_delta > 0 else ("decreased" if borrow_delta < 0 else "remained unchanged")
        insights.append(
            {
                "kind": "Calculated Observation",
                "badge_class": "success" if borrow_delta >= 0 else "warning",
                "title": f"30-Day Borrowing Activity {trend_word.title()}",
                "detail": (
                    f"{cur_borrows} loan(s) issued in the last 30 days vs. "
                    f"{prev_borrows} in the prior 30-day window ({borrow_delta:+d})."
                ),
            }
        )

    cur_overdue = sum(
        1
        for tx in all_issues
        if tx.due_date and cur_start <= tx.due_date <= today and tx.overdue_days(as_of=today) > 0
    )
    prev_overdue = sum(
        1
        for tx in all_issues
        if tx.due_date and prev_start <= tx.due_date <= prev_end and tx.overdue_days(as_of=today) > 0
    )
    ov_delta = cur_overdue - prev_overdue
    insights.append(
        {
            "kind": "Calculated Observation",
            "badge_class": "danger" if ov_delta > 0 else "success",
            "title": "Overdue Activity Comparison (30-Day Window)",
            "detail": (
                f"{cur_overdue} loan(s) due in the last 30 days went overdue vs. "
                f"{prev_overdue} in the preceding 30 days ({ov_delta:+d})."
            ),
        }
    )

    # 4. Inventory shortages
    shortages = [
        b
        for b in books
        if (b.total_copies or 0) > 0 and ((b.available_copies or 0) == 0 or (b.available_copies / float(b.total_copies)) <= 0.25)
    ]
    if shortages:
        shortage_names = ", ".join(f"{b.title} ({b.available_copies}/{b.total_copies})" for b in shortages[:3])
        insights.append(
            {
                "kind": "Calculated Observation",
                "badge_class": "warning",
                "title": f"Inventory Shortage Alert ({len(shortages)} title(s))",
                "detail": f"Low or zero available shelf stock: {shortage_names}.",
            }
        )

    # 5. Explicitly labeled Heuristic Projection (when enough circulation exists)
    if cur_borrows >= 2:
        insights.append(
            {
                "kind": "Trend Projection (Heuristic)",
                "badge_class": "secondary",
                "title": "Next 30-Day Estimated Demand",
                "detail": (
                    f"Based purely on the recent 30-day run rate ({cur_borrows} loans), "
                    f"similar demand (~{cur_borrows} issues) is projected if term activity remains steady."
                ),
            }
        )

    return insights


def get_system_health_status() -> dict[str, Any]:
    """
    Perform a safe live database connectivity check and summarize recent failed audit events.
    Never exposes DB URIs, passwords, tokens, or environment configuration.
    """
    t0 = time_mod.perf_counter()
    db_connected = False
    db_error_label = None
    table_count = 0
    dialect_label = "SQLite" if db.engine.dialect.name == "sqlite" else "MySQL"

    try:
        db.session.execute(text("SELECT 1"))
        db_connected = True
        table_count = len(inspect(db.engine).get_table_names())
    except Exception as exc:
        db_error_label = type(exc).__name__

    latency_ms = round((time_mod.perf_counter() - t0) * 1000.0, 2)
    checked_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    recent_failures = (
        ActivityLog.query.filter(ActivityLog.status == ActivityLog.STATUS_FAILED)
        .order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
        .limit(5)
        .all()
    )
    failure_events = [
        {
            "id": log.id,
            "action": log.action_label,
            "role": log.role,
            "detail": log.description,
            "recorded_at": log.created_at.strftime("%Y-%m-%d %H:%M UTC") if log.created_at else "",
        }
        for log in recent_failures
    ]

    return {
        "application_status": "Operational" if db_connected else "Degraded",
        "backend_status": "Healthy" if db_connected else "Check Required",
        "database_status": "Connected" if db_connected else f"Error ({db_error_label})",
        "database_engine": dialect_label,
        "schema_tables_count": table_count,
        "db_latency_ms": latency_ms,
        "last_checked_utc": checked_at,
        "recent_errors_count": len(failure_events),
        "recent_errors": failure_events,
    }


def get_paginated_audit_overview(page: int = 1, per_page: int = 6) -> dict[str, Any]:
    """Return paginated immutable Audit Log records for the Admin Dashboard overview."""
    pagination = (
        ActivityLog.query.order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
        .paginate(page=max(1, page), per_page=per_page, error_out=False)
    )
    items = [
        {
            "id": log.id,
            "action": log.action,
            "action_label": log.action_label,
            "actor_name": log.actor_name,
            "role": log.role,
            "status": log.status,
            "description": log.description,
            "timestamp": log.created_at.strftime("%b %d, %Y %H:%M UTC") if log.created_at else "",
        }
        for log in pagination.items
    ]
    return {
        "items": items,
        "page": pagination.page,
        "pages": pagination.pages,
        "total": pagination.total,
        "has_prev": pagination.has_prev,
        "has_next": pagination.has_next,
    }


def save_admin_dashboard_preferences(
    user_id: int,
    default_date_preset: str,
    widget_order: list[str],
    hidden_widgets: list[str],
) -> AdminDashboardPreference:
    """Validate and persist Admin dashboard customization preferences."""
    cleaned_preset = (default_date_preset or "6m").strip().lower()
    if cleaned_preset not in ALLOWED_PRESETS:
        raise ValueError(f"Default date range must be one of: {', '.join(ALLOWED_PRESETS)}.")

    sanitized_order = [w for w in (widget_order or []) if w in DEFAULT_WIDGET_ORDER]
    for w in DEFAULT_WIDGET_ORDER:
        if w not in sanitized_order:
            sanitized_order.append(w)

    sanitized_hidden = []
    for w in (hidden_widgets or []):
        if w in DEFAULT_WIDGET_ORDER and w not in sanitized_hidden:
            sanitized_hidden.append(w)

    pref = AdminDashboardPreference.get_or_create_for_admin(user_id)
    pref.default_date_preset = cleaned_preset
    pref.widget_order_json = json.dumps(sanitized_order)
    pref.hidden_widgets_json = json.dumps(sanitized_hidden)
    db.session.commit()
    return pref


def get_admin_intelligence_bundle(
    admin_user: User,
    preset: Optional[str] = None,
    date_from_raw: str = "",
    date_to_raw: str = "",
    activity_page: int = 1,
) -> dict[str, Any]:
    """Build complete Phase 10 Admin Dashboard intelligence payload."""
    pref = AdminDashboardPreference.get_or_create_for_admin(admin_user.id)
    effective_preset = (preset or pref.default_date_preset or "6m").strip().lower()

    date_ctx = resolve_admin_date_range(
        preset=effective_preset,
        date_from_raw=date_from_raw,
        date_to_raw=date_to_raw,
    )
    overview = get_advanced_overview_metrics()
    charts = get_advanced_analytics_charts(date_ctx["date_from"], date_ctx["date_to"])
    insights = compute_library_performance_insights()
    health = get_system_health_status()
    audit_feed = get_paginated_audit_overview(page=activity_page, per_page=6)

    return {
        "date_filter": {
            "valid": date_ctx["valid"],
            "error": date_ctx["error"],
            "preset": date_ctx["preset"],
            "label": date_ctx["label"],
            "date_from": date_ctx["date_from"].isoformat(),
            "date_to": date_ctx["date_to"].isoformat(),
            "display_range": date_ctx.get("display_range", ""),
            "presets": ADMIN_DATE_PRESETS,
        },
        "overview": overview,
        "charts": charts,
        "insights": insights,
        "health": health,
        "audit_feed": audit_feed,
        "preferences": pref.to_dict(),
    }
