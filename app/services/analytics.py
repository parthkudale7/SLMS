"""
Admin Dashboard Analytics & Database Aggregation Service (Phase 3.2).

Queries actual MySQL / SQLite database tables via SQLAlchemy.
Handles missing optional modules (books, categories, book_issues) gracefully
without fabricating statistics or activity records.
"""

from datetime import date, datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import func, inspect, text
from sqlalchemy.orm import joinedload

from app import db
from app.models.student import Student
from app.models.user import User


def _get_existing_tables() -> set:
    """Return all table names present in the connected database."""
    return set(inspect(db.engine).get_table_names())


def _get_table_columns(table_name: str) -> set:
    """Return column names for an existing table."""
    return {col["name"] for col in inspect(db.engine).get_columns(table_name)}


def _shift_month(year: int, month: int, offset: int):
    """Return (year, month) shifted by offset months."""
    total = (year * 12 + (month - 1)) + offset
    return total // 12, (total % 12) + 1


def _build_month_window(months: int, today: Optional[date] = None) -> List[Dict[str, str]]:
    """Build an ordered list of the last `months` calendar months up to `today`."""
    ref = today or date.today()
    window = []
    for offset in range(-(months - 1), 1):
        yr, mo = _shift_month(ref.year, ref.month, offset)
        dt = date(yr, mo, 1)
        window.append(
            {
                "key": f"{yr:04d}-{mo:02d}",
                "label": dt.strftime("%b %Y"),
            }
        )
    return window


def _parse_timestamp(value: Any) -> Optional[datetime]:
    """Normalize datetime or ISO string values returned by raw SQL queries."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    if isinstance(value, str):
        for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                return datetime.strptime(value, fmt)
            except ValueError:
                continue
    return None


def _resolve_issue_table(existing_tables: set) -> Optional[str]:
    """Identify the circulation/issue table name if present."""
    for candidate in ("book_issues", "issued_books", "borrowings", "transactions"):
        if candidate in existing_tables:
            return candidate
    return None


def get_overview_statistics() -> Dict[str, Any]:
    """
    Query real-time statistics for the 4 Admin Dashboard overview cards
    and system account summary.
    """
    existing_tables = _get_existing_tables()
    server_today = date.today()

    # ── 1. Students & Users (Phase 2 tables — always present) ───────
    total_students = db.session.query(func.count(func.distinct(Student.id))).scalar() or 0
    active_students = (
        db.session.query(func.count(func.distinct(Student.id)))
        .join(User, Student.user_id == User.id)
        .filter(User.is_active.is_(True))
        .scalar()
        or 0
    )
    inactive_students = (
        db.session.query(func.count(func.distinct(Student.id)))
        .join(User, Student.user_id == User.id)
        .filter(User.is_active.is_(False))
        .scalar()
        or 0
    )

    total_librarians = (
        db.session.query(func.count(User.id))
        .filter(User.role == User.ROLE_LIBRARIAN)
        .scalar()
        or 0
    )
    total_admins = (
        db.session.query(func.count(User.id))
        .filter(User.role == User.ROLE_ADMIN)
        .scalar()
        or 0
    )
    total_users = db.session.query(func.count(User.id)).scalar() or 0

    # ── 2. Total Books (titles & physical copies if table exists) ───
    has_books = "books" in existing_tables
    book_titles: Optional[int] = None
    book_copies: Optional[int] = None
    if has_books:
        book_cols = _get_table_columns("books")
        book_titles = db.session.execute(text("SELECT COUNT(DISTINCT id) FROM books")).scalar() or 0
        if "total_copies" in book_cols:
            book_copies = (
                db.session.execute(
                    text("SELECT COALESCE(SUM(COALESCE(total_copies, 0)), 0) FROM books")
                ).scalar()
                or 0
            )
        elif "quantity" in book_cols:
            book_copies = (
                db.session.execute(
                    text("SELECT COALESCE(SUM(COALESCE(quantity, 0)), 0) FROM books")
                ).scalar()
                or 0
            )

    # ── 3 & 4. Books Currently Issued & Overdue Books ───────────────
    issue_table = _resolve_issue_table(existing_tables)
    has_issues = issue_table is not None
    active_issues: Optional[int] = None
    issued_copies: Optional[int] = None
    overdue_count: Optional[int] = None
    total_issued_lifetime: Optional[int] = None
    todays_returns: Optional[int] = None

    if has_issues:
        issue_cols = _get_table_columns(issue_table)
        active_filter = _active_issue_sql_filter(issue_cols)

        total_issued_lifetime = (
            db.session.execute(
                text(f"SELECT COUNT(DISTINCT id) FROM {issue_table}")
            ).scalar()
            or 0
        )

        active_issues = (
            db.session.execute(
                text(f"SELECT COUNT(DISTINCT id) FROM {issue_table} WHERE {active_filter}")
            ).scalar()
            or 0
        )

        if "quantity" in issue_cols:
            issued_copies = (
                db.session.execute(
                    text(
                        f"SELECT COALESCE(SUM(COALESCE(quantity, 1)), 0) "
                        f"FROM {issue_table} WHERE {active_filter}"
                    )
                ).scalar()
                or 0
            )
        else:
            issued_copies = active_issues

        if "return_date" in issue_cols:
            todays_returns = (
                db.session.execute(
                    text(
                        f"SELECT COUNT(DISTINCT id) FROM {issue_table} "
                        f"WHERE return_date IS NOT NULL AND DATE(return_date) = :today"
                    ),
                    {"today": server_today.isoformat()},
                ).scalar()
                or 0
            )
        else:
            todays_returns = 0

        if "due_date" in issue_cols:
            overdue_count = (
                db.session.execute(
                    text(
                        f"SELECT COUNT(DISTINCT id) FROM {issue_table} "
                        f"WHERE {active_filter} AND DATE(due_date) < :today"
                    ),
                    {"today": server_today.isoformat()},
                ).scalar()
                or 0
            )
        else:
            overdue_count = 0

    missing_modules = []
    if not has_books:
        missing_modules.append("books")
    if "categories" not in existing_tables:
        missing_modules.append("categories")
    if not has_issues:
        missing_modules.append("book_issues")

    return {
        "cards": {
            "total_books": {
                "available": has_books,
                "titles_count": book_titles,
                "copies_count": book_copies,
            },
            "total_students": {
                "available": True,
                "total": total_students,
                "active": active_students,
                "inactive": inactive_students,
            },
            "books_issued": {
                "available": has_issues,
                "active_transactions": active_issues,
                "copies_borrowed": issued_copies,
                "total_issued": total_issued_lifetime,
                "todays_returns": todays_returns,
            },
            "overdue_books": {
                "available": has_issues,
                "count": overdue_count,
                "server_date": server_today.isoformat(),
            },
        },
        "accounts": {
            "total_users": total_users,
            "total_students": total_students,
            "active_students": active_students,
            "inactive_students": inactive_students,
            "total_librarians": total_librarians,
            "total_admins": total_admins,
        },
        "missing_modules": missing_modules,
    }


def _active_issue_sql_filter(issue_cols: set) -> str:
    """
    Build a dialect-safe SQL predicate matching active (unreturned) borrowing rows.
    Excludes any row where return_date is populated or status == 'RETURNED'.
    """
    clauses = []
    if "return_date" in issue_cols:
        clauses.append("return_date IS NULL")
    if "status" in issue_cols:
        clauses.append("UPPER(COALESCE(status, 'ISSUED')) != 'RETURNED'")
    return " AND ".join(clauses) if clauses else "1=1"


def _returned_issue_sql_filter(issue_cols: set) -> str:
    """Build a predicate matching returned borrowing rows."""
    clauses = []
    if "return_date" in issue_cols:
        clauses.append("return_date IS NOT NULL")
    if "status" in issue_cols:
        clauses.append("UPPER(COALESCE(status, '')) = 'RETURNED'")
    return "(" + " OR ".join(clauses) + ")" if clauses else "1=0"


def get_monthly_issuing_trends(months: int = 6) -> Dict[str, Any]:
    """
    Aggregate monthly book issuing counts over the last `months` (6 or 12).
    Zero-fills months without transactions.
    """
    existing_tables = _get_existing_tables()
    issue_table = _resolve_issue_table(existing_tables)

    if not issue_table:
        return {
            "available": False,
            "months": months,
            "labels": [],
            "counts": [],
            "total_in_range": 0,
            "message": "Issue & Return transactions table has not been implemented yet.",
        }

    issue_cols = _get_table_columns(issue_table)
    date_col = "issue_date" if "issue_date" in issue_cols else (
        "created_at" if "created_at" in issue_cols else None
    )
    if not date_col:
        return {
            "available": False,
            "months": months,
            "labels": [],
            "counts": [],
            "total_in_range": 0,
            "message": "Transaction date column unavailable.",
        }

    today = date.today()
    window = _build_month_window(months, today=today)
    start_date_str = f"{window[0]['key']}-01"

    dialect = db.engine.dialect.name
    if dialect == "mysql":
        month_expr = f"DATE_FORMAT({date_col}, '%Y-%m')"
    else:
        month_expr = f"strftime('%Y-%m', {date_col})"

    rows = db.session.execute(
        text(
            f"SELECT {month_expr} AS ym, COUNT(id) AS total "
            f"FROM {issue_table} "
            f"WHERE {date_col} IS NOT NULL AND DATE({date_col}) >= :start_date "
            f"GROUP BY ym ORDER BY ym ASC"
        ),
        {"start_date": start_date_str},
    ).fetchall()

    counts_by_month = {row[0]: int(row[1] or 0) for row in rows if row[0]}
    labels = [entry["label"] for entry in window]
    counts = [counts_by_month.get(entry["key"], 0) for entry in window]

    return {
        "available": True,
        "months": months,
        "labels": labels,
        "counts": counts,
        "total_in_range": sum(counts),
        "has_transactions": sum(counts) > 0,
    }


def get_category_distribution() -> Dict[str, Any]:
    """
    Aggregate book counts and percentage distribution across categories.
    Guards against NULL categories and division by zero.
    """
    existing_tables = _get_existing_tables()
    has_books = "books" in existing_tables
    has_categories = "categories" in existing_tables

    if not has_books or not has_categories:
        return {
            "available": False,
            "labels": [],
            "counts": [],
            "percentages": [],
            "total_books": 0,
            "message": "Books and Categories tables have not been implemented yet.",
        }

    book_cols = _get_table_columns("books")
    if "category_id" in book_cols:
        rows = db.session.execute(
            text(
                "SELECT COALESCE(c.name, 'Uncategorized') AS category_name, "
                "COUNT(DISTINCT b.id) AS book_count "
                "FROM categories c "
                "LEFT JOIN books b ON b.category_id = c.id "
                "GROUP BY c.id, c.name "
                "ORDER BY book_count DESC, category_name ASC"
            )
        ).fetchall()

        uncategorized_count = (
            db.session.execute(
                text("SELECT COUNT(DISTINCT id) FROM books WHERE category_id IS NULL")
            ).scalar()
            or 0
        )
    elif "category" in book_cols:
        rows = db.session.execute(
            text(
                "SELECT COALESCE(NULLIF(TRIM(category), ''), 'Uncategorized') AS category_name, "
                "COUNT(DISTINCT id) AS book_count "
                "FROM books "
                "GROUP BY category_name "
                "ORDER BY book_count DESC, category_name ASC"
            )
        ).fetchall()
        uncategorized_count = 0
    else:
        return {
            "available": False,
            "labels": [],
            "counts": [],
            "percentages": [],
            "total_books": 0,
            "message": "Book category linkage column unavailable.",
        }

    labels: List[str] = []
    counts: List[int] = []
    for name, count in rows:
        labels.append(str(name))
        counts.append(int(count or 0))

    if uncategorized_count > 0:
        if "Uncategorized" in labels:
            idx = labels.index("Uncategorized")
            counts[idx] += int(uncategorized_count)
        else:
            labels.append("Uncategorized")
            counts.append(int(uncategorized_count))

    total_books = sum(counts)
    percentages = [
        round((c / total_books) * 100, 1) if total_books > 0 else 0.0
        for c in counts
    ]

    return {
        "available": True,
        "labels": labels,
        "counts": counts,
        "percentages": percentages,
        "total_books": total_books,
        "has_data": total_books > 0 and len(labels) > 0,
    }


def get_usage_overview() -> Dict[str, Any]:
    """
    Retrieve actual circulation usage metrics (when available) alongside
    real database-backed account and department distribution.
    """
    existing_tables = _get_existing_tables()
    issue_table = _resolve_issue_table(existing_tables)
    server_today = date.today()

    circulation = {
        "available": False,
        "total_transactions": None,
        "active_transactions": None,
        "returned_transactions": None,
        "overdue_transactions": None,
    }

    if issue_table:
        issue_cols = _get_table_columns(issue_table)
        active_filter = _active_issue_sql_filter(issue_cols)
        returned_filter = _returned_issue_sql_filter(issue_cols)

        total_tx = (
            db.session.execute(text(f"SELECT COUNT(DISTINCT id) FROM {issue_table}")).scalar()
            or 0
        )
        active_tx = (
            db.session.execute(
                text(f"SELECT COUNT(DISTINCT id) FROM {issue_table} WHERE {active_filter}")
            ).scalar()
            or 0
        )
        returned_tx = (
            db.session.execute(
                text(f"SELECT COUNT(DISTINCT id) FROM {issue_table} WHERE {returned_filter}")
            ).scalar()
            or 0
        )
        overdue_tx = 0
        if "due_date" in issue_cols:
            overdue_tx = (
                db.session.execute(
                    text(
                        f"SELECT COUNT(DISTINCT id) FROM {issue_table} "
                        f"WHERE {active_filter} AND DATE(due_date) < :today"
                    ),
                    {"today": server_today.isoformat()},
                ).scalar()
                or 0
            )

        circulation = {
            "available": True,
            "total_transactions": int(total_tx),
            "active_transactions": int(active_tx),
            "returned_transactions": int(returned_tx),
            "overdue_transactions": int(overdue_tx),
        }

    # Real SQL-aggregated department distribution from students table
    dept_rows = (
        db.session.query(Student.department, func.count(Student.id))
        .group_by(Student.department)
        .order_by(func.count(Student.id).desc(), Student.department.asc())
        .all()
    )
    departments = [
        {"department": dept, "count": int(cnt)} for dept, cnt in dept_rows
    ]

    return {
        "circulation": circulation,
        "departments": departments,
    }


def get_recent_activities(limit: int = 8) -> List[Dict[str, Any]]:
    """
    Build a database-backed recent activity feed using actual records
    from users/students (and books/issues if those tables exist).
    Never exposes password hashes or fabricates events.
    """
    existing_tables = _get_existing_tables()
    events: List[Dict[str, Any]] = []

    # 1. Real User & Student registrations/provisions (single query via joinedload)
    recent_users = (
        User.query.options(joinedload(User.student))
        .order_by(User.created_at.desc(), User.id.desc())
        .limit(limit)
        .all()
    )

    for account in recent_users:
        if account.role == User.ROLE_STUDENT:
            action = "Student Registration"
            if account.student:
                detail = f"Roll: {account.student.roll_number} · {account.student.department}"
            else:
                detail = "Student profile"
        elif account.role == User.ROLE_LIBRARIAN:
            action = "Librarian Account"
            detail = "Library staff access provisioned"
        else:
            action = "Admin Account"
            detail = "Administrator account created"

        events.append(
            {
                "action": action,
                "name": account.full_name,
                "email": account.email,
                "role": account.role,
                "detail": detail,
                "timestamp": account.created_at.isoformat() if account.created_at else None,
                "timestamp_display": (
                    account.created_at.strftime("%Y-%m-%d %H:%M")
                    if account.created_at
                    else "N/A"
                ),
                "_sort_dt": account.created_at or datetime.min,
                "is_active": bool(account.is_active),
            }
        )

    # 2. Optional: Recent books added (if books table exists)
    if "books" in existing_tables:
        book_cols = _get_table_columns("books")
        if "created_at" in book_cols and "title" in book_cols:
            book_rows = db.session.execute(
                text(
                    "SELECT title, created_at FROM books "
                    "WHERE created_at IS NOT NULL ORDER BY created_at DESC LIMIT :lim"
                ),
                {"lim": limit},
            ).fetchall()
            for title, created_at in book_rows:
                parsed_dt = _parse_timestamp(created_at)
                events.append(
                    {
                        "action": "Book Added",
                        "name": str(title),
                        "email": "Catalog Inventory",
                        "role": "BOOK",
                        "detail": "New title added to catalog",
                        "timestamp": parsed_dt.isoformat() if parsed_dt else None,
                        "timestamp_display": (
                            parsed_dt.strftime("%Y-%m-%d %H:%M") if parsed_dt else "N/A"
                        ),
                        "_sort_dt": parsed_dt or datetime.min,
                        "is_active": True,
                    }
                )

    # 3. Optional: Recent issue/return transactions (if issue table exists)
    issue_table = _resolve_issue_table(existing_tables)
    if issue_table:
        issue_cols = _get_table_columns(issue_table)
        if "issue_date" in issue_cols:
            select_cols = ["id", "issue_date"]
            if "return_date" in issue_cols:
                select_cols.append("return_date")
            if "status" in issue_cols:
                select_cols.append("status")

            tx_rows = db.session.execute(
                text(
                    f"SELECT {', '.join(select_cols)} FROM {issue_table} "
                    f"ORDER BY issue_date DESC, id DESC LIMIT :lim"
                ),
                {"lim": limit},
            ).mappings().all()

            for row in tx_rows:
                is_returned = bool(row.get("return_date")) or (
                    str(row.get("status") or "").upper() == "RETURNED"
                )
                tx_dt = _parse_timestamp(
                    row.get("return_date") if is_returned and row.get("return_date") else row.get("issue_date")
                )
                events.append(
                    {
                        "action": "Book Returned" if is_returned else "Book Issued",
                        "name": f"Transaction #{row['id']}",
                        "email": "Circulation",
                        "role": "CIRCULATION",
                        "detail": "Returned to library" if is_returned else "Active circulation loan",
                        "timestamp": tx_dt.isoformat() if tx_dt else None,
                        "timestamp_display": (
                            tx_dt.strftime("%Y-%m-%d %H:%M") if tx_dt else "N/A"
                        ),
                        "_sort_dt": tx_dt or datetime.min,
                        "is_active": True,
                    }
                )

    events.sort(key=lambda e: e["_sort_dt"], reverse=True)
    trimmed = events[:limit]
    for item in trimmed:
        item.pop("_sort_dt", None)
    return trimmed


def get_full_dashboard_payload(months: int = 6, activity_limit: int = 8) -> Dict[str, Any]:
    """Assemble the complete Admin Dashboard JSON payload in one service call."""
    overview = get_overview_statistics()
    return {
        "status": "success",
        "overview": overview,
        "issuing_trends": get_monthly_issuing_trends(months=months),
        "category_distribution": get_category_distribution(),
        "usage_overview": get_usage_overview(),
        "recent_activity": get_recent_activities(limit=activity_limit),
    }
