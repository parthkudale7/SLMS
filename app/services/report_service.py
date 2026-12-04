"""
Reports & Analytics Service Layer (Phase 6).

Queries live SQLAlchemy models (Book, Category, Student, Librarian, User, BookIssue,
FinePayment, LibraryRule) for date-filtered KPIs, Chart.js datasets, and
searchable/sortable/filterable tabular reports without creating duplicate tables.
"""

from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
import math
from typing import Any, Optional

from sqlalchemy import func
from sqlalchemy.orm import joinedload

from app import db
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.category import Category
from app.models.fine_payment import FinePayment
from app.models.library_rule import LibraryRule
from app.models.student import Student
from app.models.user import User
from app.services.circulation_service import sync_overdue_statuses


DATE_PRESETS = {
    "today": "Today",
    "7d": "Last 7 Days",
    "30d": "Last 30 Days",
    "6m": "Last 6 Months",
    "custom": "Custom Date Range",
}

REPORT_TYPES = {
    "borrowing": "Book Borrowing History",
    "students": "Student Borrowing History",
    "overdue": "Overdue Book Reports",
    "fines": "Fine Collection Reports",
    "inventory": "Book Inventory Reports",
}


def _shift_month(year: int, month: int, offset: int) -> tuple[int, int]:
    """Return (year, month) shifted by `offset` calendar months."""
    total = (year * 12 + (month - 1)) + offset
    return total // 12, (total % 12) + 1


def resolve_date_range(
    preset: str = "6m",
    date_from_raw: str = "",
    date_to_raw: str = "",
    today: Optional[date] = None,
) -> dict[str, Any]:
    """
    Validate and resolve date-range filter parameters on the backend.
    Supports: today, 7d, 30d, 6m, and custom (YYYY-MM-DD .. YYYY-MM-DD).
    """
    ref_today = today or date.today()
    cleaned_preset = (preset or "6m").strip().lower()
    if cleaned_preset not in DATE_PRESETS:
        cleaned_preset = "custom" if (date_from_raw or date_to_raw) else "__invalid__"

    if cleaned_preset == "__invalid__":
        return {
            "valid": False,
            "error": "Invalid date range preset selected.",
            "preset": "6m",
            "label": DATE_PRESETS["6m"],
            "date_from": date(*_shift_month(ref_today.year, ref_today.month, -5), 1),
            "date_to": ref_today,
            "display_range": "",
        }

    if cleaned_preset == "today":
        start_dt = ref_today
        end_dt = ref_today
    elif cleaned_preset == "7d":
        start_dt = ref_today - timedelta(days=6)
        end_dt = ref_today
    elif cleaned_preset == "30d":
        start_dt = ref_today - timedelta(days=29)
        end_dt = ref_today
    elif cleaned_preset == "6m":
        yr, mo = _shift_month(ref_today.year, ref_today.month, -5)
        start_dt = date(yr, mo, 1)
        end_dt = ref_today
    else:
        # Custom date range
        raw_from = (date_from_raw or "").strip()
        raw_to = (date_to_raw or "").strip()
        if not raw_from or not raw_to:
            yr, mo = _shift_month(ref_today.year, ref_today.month, -5)
            return {
                "valid": False,
                "error": "Custom date range requires both Start Date and End Date.",
                "preset": "custom",
                "label": DATE_PRESETS["custom"],
                "date_from": date(yr, mo, 1),
                "date_to": ref_today,
                "display_range": f"{date(yr, mo, 1).isoformat()} to {ref_today.isoformat()}",
            }
        try:
            start_dt = datetime.strptime(raw_from, "%Y-%m-%d").date()
            end_dt = datetime.strptime(raw_to, "%Y-%m-%d").date()
        except ValueError:
            yr, mo = _shift_month(ref_today.year, ref_today.month, -5)
            return {
                "valid": False,
                "error": "Invalid custom date format. Please use YYYY-MM-DD.",
                "preset": "custom",
                "label": DATE_PRESETS["custom"],
                "date_from": date(yr, mo, 1),
                "date_to": ref_today,
                "display_range": f"{date(yr, mo, 1).isoformat()} to {ref_today.isoformat()}",
            }
        if start_dt > end_dt:
            return {
                "valid": False,
                "error": "Start Date cannot be later than End Date.",
                "preset": "custom",
                "label": DATE_PRESETS["custom"],
                "date_from": end_dt,
                "date_to": end_dt,
                "display_range": f"{end_dt.isoformat()} to {end_dt.isoformat()}",
            }

    return {
        "valid": True,
        "error": None,
        "preset": cleaned_preset,
        "label": DATE_PRESETS[cleaned_preset],
        "date_from": start_dt,
        "date_to": end_dt,
        "display_range": (
            f"{DATE_PRESETS[cleaned_preset]} ({start_dt.isoformat()} to {end_dt.isoformat()})"
        ),
    }


def get_report_summary_metrics(date_from: date, date_to: date) -> dict[str, Any]:
    """Compute all 8 live database KPI cards for the Reports & Analytics dashboard."""
    sync_overdue_statuses()
    today = date.today()
    rules = LibraryRule.get_active_rules()

    book_totals = db.session.query(
        func.count(Book.id),
        func.coalesce(func.sum(Book.total_copies), 0),
        func.coalesce(func.sum(Book.available_copies), 0),
    ).first()
    total_books = int(book_totals[0] or 0)
    total_copies = int(book_totals[1] or 0)
    available_copies = int(book_totals[2] or 0)

    total_students = (
        db.session.query(func.count(Student.id))
        .join(User, Student.user_id == User.id)
        .filter(User.role == User.ROLE_STUDENT)
        .scalar()
        or 0
    )
    active_students = (
        db.session.query(func.count(Student.id))
        .join(User, Student.user_id == User.id)
        .filter(User.role == User.ROLE_STUDENT, User.is_active.is_(True))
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

    total_books_issued = BookIssue.query.count()
    issued_in_range = BookIssue.query.filter(
        BookIssue.issue_date >= date_from,
        BookIssue.issue_date <= date_to,
    ).count()

    currently_borrowed_books = BookIssue.query.filter(
        BookIssue.return_date.is_(None),
        BookIssue.status != BookIssue.STATUS_RETURNED,
    ).count()

    returned_books = BookIssue.query.filter(
        BookIssue.return_date.isnot(None) | (BookIssue.status == BookIssue.STATUS_RETURNED)
    ).count()
    returned_in_range = BookIssue.query.filter(
        BookIssue.return_date.isnot(None),
        BookIssue.return_date >= date_from,
        BookIssue.return_date <= date_to,
    ).count()

    overdue_books = BookIssue.query.filter(
        BookIssue.return_date.is_(None),
        BookIssue.status != BookIssue.STATUS_RETURNED,
        BookIssue.due_date < today,
    ).count()

    total_fines_collected = Decimal(
        str(db.session.query(func.coalesce(func.sum(FinePayment.amount_paid), 0)).scalar() or 0)
    ).quantize(Decimal("0.01"))

    range_start_dt = datetime.combine(date_from, time.min, tzinfo=timezone.utc)
    range_end_dt = datetime.combine(date_to, time.max, tzinfo=timezone.utc)
    fines_in_range = Decimal(
        str(
            db.session.query(func.coalesce(func.sum(FinePayment.amount_paid), 0))
            .filter(FinePayment.paid_at >= range_start_dt, FinePayment.paid_at <= range_end_dt)
            .scalar()
            or 0
        )
    ).quantize(Decimal("0.01"))

    outstanding_fines = Decimal("0.00")
    for tx in BookIssue.query.all():
        outstanding_fines += tx.outstanding_fine(as_of=today, fine_rate=rules.fine_rate_decimal)

    return {
        "total_books": total_books,
        "total_copies": total_copies,
        "available_copies": available_copies,
        "total_students": int(total_students),
        "active_students": int(active_students),
        "total_librarians": int(total_librarians),
        "active_librarians": int(active_librarians),
        "total_books_issued": total_books_issued,
        "issued_in_range": issued_in_range,
        "currently_borrowed_books": currently_borrowed_books,
        "returned_books": returned_books,
        "returned_in_range": returned_in_range,
        "overdue_books": overdue_books,
        "total_fines_collected": float(total_fines_collected),
        "total_fines_collected_str": f"{total_fines_collected:.2f}",
        "fines_in_range": float(fines_in_range),
        "fines_in_range_str": f"{fines_in_range:.2f}",
        "outstanding_fines_str": f"{outstanding_fines:.2f}",
    }


def _build_month_buckets(date_from: date, date_to: date) -> list[dict[str, Any]]:
    """
    Build ordered monthly buckets covering `[date_from, date_to]`,
    expanding backward to at least 6 months so monthly trend lines always display a series.
    """
    end_ym = (date_to.year, date_to.month)
    start_ym = (date_from.year, date_from.month)
    months_span = (end_ym[0] - start_ym[0]) * 12 + (end_ym[1] - start_ym[1]) + 1
    if months_span < 6:
        start_ym = _shift_month(end_ym[0], end_ym[1], -5)
        months_span = 6
    elif months_span > 24:
        start_ym = _shift_month(end_ym[0], end_ym[1], -23)
        months_span = 24

    buckets = []
    for i in range(months_span):
        yr, mo = _shift_month(start_ym[0], start_ym[1], i)
        buckets.append(
            {
                "key": f"{yr:04d}-{mo:02d}",
                "label": date(yr, mo, 1).strftime("%b %Y"),
                "start": date(yr, mo, 1),
            }
        )
    return buckets


def get_report_charts_payload(date_from: date, date_to: date) -> dict[str, Any]:
    """Assemble all 6 Chart.js datasets directly from live database records."""
    sync_overdue_statuses()
    today = date.today()

    # 1 & 2. Monthly Issuing & Return Trends
    buckets = _build_month_buckets(date_from, date_to)
    window_start = buckets[0]["start"]
    window_end = date_to

    issue_rows = BookIssue.query.filter(
        BookIssue.issue_date >= window_start,
        BookIssue.issue_date <= window_end,
    ).all()
    return_rows = BookIssue.query.filter(
        BookIssue.return_date.isnot(None),
        BookIssue.return_date >= window_start,
        BookIssue.return_date <= window_end,
    ).all()

    issue_by_ym: dict[str, int] = defaultdict(int)
    for tx in issue_rows:
        issue_by_ym[tx.issue_date.strftime("%Y-%m")] += 1

    return_by_ym: dict[str, int] = defaultdict(int)
    for tx in return_rows:
        if tx.return_date:
            return_by_ym[tx.return_date.strftime("%Y-%m")] += 1

    month_labels = [b["label"] for b in buckets]
    issuing_counts = [issue_by_ym[b["key"]] for b in buckets]
    return_counts = [return_by_ym[b["key"]] for b in buckets]

    # 3. Most Borrowed Books (Top 10 in selected date range)
    top_book_rows = (
        db.session.query(Book.title, func.count(BookIssue.id).label("borrow_count"))
        .join(BookIssue, BookIssue.book_id == Book.id)
        .filter(BookIssue.issue_date >= date_from, BookIssue.issue_date <= date_to)
        .group_by(Book.id, Book.title)
        .order_by(func.count(BookIssue.id).desc(), Book.title.asc())
        .limit(10)
        .all()
    )

    # 4. Most Active Students (Top 10 in selected date range)
    top_student_rows = (
        db.session.query(
            User.full_name,
            Student.student_id,
            Student.id,
            func.count(BookIssue.id).label("borrow_count"),
        )
        .join(Student, BookIssue.student_id == Student.id)
        .join(User, Student.user_id == User.id)
        .filter(BookIssue.issue_date >= date_from, BookIssue.issue_date <= date_to)
        .group_by(Student.id, User.full_name, Student.student_id)
        .order_by(func.count(BookIssue.id).desc(), User.full_name.asc())
        .limit(10)
        .all()
    )

    # 5. Book Category Distribution (Unique titles per category)
    cat_rows = (
        db.session.query(Category.name, func.count(Book.id).label("book_count"))
        .outerjoin(Book, Book.category_id == Category.id)
        .group_by(Category.id, Category.name)
        .order_by(func.count(Book.id).desc(), Category.name.asc())
        .all()
    )

    # 6. Overdue Books Statistics (within selected date range)
    range_txs = BookIssue.query.filter(
        BookIssue.issue_date >= date_from,
        BookIssue.issue_date <= date_to,
    ).all()
    on_time_active = 0
    overdue_active = 0
    returned_on_time = 0
    returned_late = 0
    for tx in range_txs:
        if tx.is_returned:
            if tx.return_date and tx.due_date and tx.return_date > tx.due_date:
                returned_late += 1
            else:
                returned_on_time += 1
        else:
            if tx.due_date and tx.due_date < today:
                overdue_active += 1
            else:
                on_time_active += 1

    return {
        "issuing_trends": {
            "labels": month_labels,
            "counts": issuing_counts,
            "total": sum(issuing_counts),
        },
        "return_trends": {
            "labels": month_labels,
            "counts": return_counts,
            "total": sum(return_counts),
        },
        "top_books": {
            "labels": [str(r[0]) for r in top_book_rows],
            "counts": [int(r[1] or 0) for r in top_book_rows],
        },
        "top_students": {
            "labels": [
                f"{r[0]} ({r[1] or f'STU-{r[2]:04d}'})" for r in top_student_rows
            ],
            "counts": [int(r[3] or 0) for r in top_student_rows],
        },
        "category_distribution": {
            "labels": [str(r[0]) for r in cat_rows],
            "counts": [int(r[1] or 0) for r in cat_rows],
        },
        "overdue_stats": {
            "labels": ["Active (On Time)", "Active (Overdue)", "Returned On Time", "Returned Late"],
            "counts": [on_time_active, overdue_active, returned_on_time, returned_late],
        },
    }


def _paginate_list(items: list[dict], page: int, per_page: int, paginate: bool) -> dict[str, Any]:
    total = len(items)
    if not paginate:
        return {
            "rows": items,
            "total_count": total,
            "page": 1,
            "pages": 1,
            "has_prev": False,
            "has_next": False,
        }
    pages = max(1, math.ceil(total / per_page)) if total > 0 else 1
    current_page = min(max(1, page), pages)
    start = (current_page - 1) * per_page
    end = start + per_page
    return {
        "rows": items[start:end],
        "total_count": total,
        "page": current_page,
        "pages": pages,
        "has_prev": current_page > 1,
        "has_next": current_page < pages,
    }


def get_report_table_data(
    report_type: str = "borrowing",
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    search: str = "",
    status_filter: str = "",
    sort_by: str = "newest",
    page: int = 1,
    per_page: int = 15,
    paginate: bool = True,
) -> dict[str, Any]:
    """
    Generate structured rows, headers, filtering, sorting, and optional pagination
    for any of the 5 Phase 6 report tables.
    """
    sync_overdue_statuses()
    today = date.today()
    rules = LibraryRule.get_active_rules()

    rtype = (report_type or "borrowing").strip().lower()
    if rtype not in REPORT_TYPES:
        rtype = "borrowing"

    resolved_from = date_from or date(2000, 1, 1)
    resolved_to = date_to or today
    cleaned_search = (search or "").strip().lower()
    cleaned_status = (status_filter or "").strip()
    cleaned_sort = (sort_by or "newest").strip().lower()

    rows: list[dict[str, Any]] = []
    columns: list[dict[str, str]] = []
    summary_note = ""

    if rtype in ("borrowing", "overdue"):
        columns = [
            {"key": "transaction_code", "label": "Transaction ID"},
            {"key": "student_id", "label": "Student ID"},
            {"key": "student_name", "label": "Student Name"},
            {"key": "book_title", "label": "Book Title"},
            {"key": "isbn", "label": "ISBN"},
            {"key": "issue_date", "label": "Issue Date"},
            {"key": "due_date", "label": "Due Date"},
            {"key": "return_date", "label": "Return Date"},
            {"key": "overdue_days", "label": "Overdue Days"},
            {"key": "status", "label": "Status"},
            {"key": "fine", "label": "Fine"},
        ]
        txs = (
            BookIssue.query.options(
                joinedload(BookIssue.student).joinedload(Student.user),
                joinedload(BookIssue.book),
            )
            .filter(
                BookIssue.issue_date >= resolved_from,
                BookIssue.issue_date <= resolved_to,
            )
            .all()
        )

        for tx in txs:
            eff_status = tx.effective_status(as_of=today)
            if rtype == "overdue" and eff_status != BookIssue.STATUS_OVERDUE:
                continue
            if rtype == "borrowing" and cleaned_status and eff_status != cleaned_status.upper():
                continue

            stu_code = tx.student.display_student_id if tx.student else f"STU-{tx.student_id}"
            stu_name = tx.student.user.full_name if tx.student and tx.student.user else "Unknown"
            book_title = tx.book.title if tx.book else f"Book #{tx.book_id}"
            book_isbn = tx.book.isbn if tx.book else "—"
            days_late = tx.overdue_days(as_of=today)
            fine_val = tx.computed_fine(as_of=today, fine_rate=rules.fine_rate_decimal)
            unpaid_val = tx.outstanding_fine(as_of=today, fine_rate=rules.fine_rate_decimal)

            if cleaned_search:
                haystack = f"{tx.transaction_code} {stu_code} {stu_name} {book_title} {book_isbn}".lower()
                if cleaned_search not in haystack:
                    continue

            rows.append(
                {
                    "id": tx.id,
                    "transaction_code": tx.transaction_code,
                    "student_id": stu_code,
                    "student_name": stu_name,
                    "book_title": book_title,
                    "isbn": book_isbn,
                    "issue_date": tx.issue_date.isoformat(),
                    "due_date": tx.due_date.isoformat(),
                    "return_date": tx.return_date.isoformat() if tx.return_date else "—",
                    "overdue_days": days_late,
                    "status": eff_status,
                    "fine": f"{fine_val:.2f}",
                    "unpaid_fine": f"{unpaid_val:.2f}",
                    "_fine_num": float(fine_val),
                    "_date_sort": tx.issue_date.isoformat(),
                }
            )

        if cleaned_sort == "oldest":
            rows.sort(key=lambda r: (r["_date_sort"], r["id"]))
        elif cleaned_sort == "title_asc":
            rows.sort(key=lambda r: r["book_title"].lower())
        elif cleaned_sort == "fine_desc":
            rows.sort(key=lambda r: (-r["_fine_num"], -r["overdue_days"]))
        elif rtype == "overdue":
            rows.sort(key=lambda r: (-r["overdue_days"], -r["_fine_num"]))
        else:
            rows.sort(key=lambda r: (r["_date_sort"], r["id"]), reverse=True)

        total_fines = sum(Decimal(r["fine"]) for r in rows)
        summary_note = f"{len(rows)} record(s) | Assessed fines: {total_fines:.2f}"

    elif rtype == "students":
        columns = [
            {"key": "student_id", "label": "Student ID"},
            {"key": "student_name", "label": "Full Name"},
            {"key": "department", "label": "Department"},
            {"key": "account_status", "label": "Account Status"},
            {"key": "total_borrowed", "label": "Total Borrowed"},
            {"key": "active_loans", "label": "Currently Borrowed"},
            {"key": "returned_count", "label": "Returned"},
            {"key": "overdue_count", "label": "Overdue"},
            {"key": "fines_paid", "label": "Fines Paid"},
            {"key": "outstanding_fines", "label": "Outstanding Fines"},
        ]

        students = (
            Student.query.join(User, Student.user_id == User.id)
            .options(joinedload(Student.user))
            .filter(User.role == User.ROLE_STUDENT)
            .all()
        )
        all_txs = BookIssue.query.filter(
            BookIssue.issue_date >= resolved_from,
            BookIssue.issue_date <= resolved_to,
        ).all()
        tx_by_student: dict[int, list[BookIssue]] = defaultdict(list)
        for tx in all_txs:
            tx_by_student[tx.student_id].append(tx)

        for stu in students:
            acc_status = "Active" if stu.user.is_active else "Inactive"
            stu_txs = tx_by_student[stu.id]
            active_cnt = 0
            returned_cnt = 0
            overdue_cnt = 0
            paid_sum = Decimal("0.00")
            outstanding_sum = Decimal("0.00")

            for tx in stu_txs:
                eff = tx.effective_status(as_of=today)
                if eff == BookIssue.STATUS_RETURNED:
                    returned_cnt += 1
                else:
                    active_cnt += 1
                    if eff == BookIssue.STATUS_OVERDUE:
                        overdue_cnt += 1
                paid_sum += tx.paid_amount
                outstanding_sum += tx.outstanding_fine(as_of=today, fine_rate=rules.fine_rate_decimal)

            if cleaned_status == "ACTIVE" and not stu.user.is_active:
                continue
            if cleaned_status == "INACTIVE" and stu.user.is_active:
                continue
            if cleaned_status == "OVERDUE" and overdue_cnt == 0:
                continue

            if cleaned_search:
                hay = f"{stu.display_student_id} {stu.user.full_name} {stu.department} {stu.roll_number}".lower()
                if cleaned_search not in hay:
                    continue

            rows.append(
                {
                    "id": stu.id,
                    "student_id": stu.display_student_id,
                    "student_name": stu.user.full_name,
                    "department": stu.department,
                    "account_status": acc_status,
                    "total_borrowed": len(stu_txs),
                    "active_loans": active_cnt,
                    "returned_count": returned_cnt,
                    "overdue_count": overdue_cnt,
                    "fines_paid": f"{paid_sum:.2f}",
                    "outstanding_fines": f"{outstanding_sum:.2f}",
                    "_out_num": float(outstanding_sum),
                }
            )

        if cleaned_sort == "title_asc":
            rows.sort(key=lambda r: r["student_name"].lower())
        elif cleaned_sort == "fine_desc":
            rows.sort(key=lambda r: (-r["_out_num"], -r["overdue_count"]))
        else:
            rows.sort(key=lambda r: (-r["total_borrowed"], -r["overdue_count"], r["student_name"].lower()))

        summary_note = f"{len(rows)} student profile(s) analyzed"

    elif rtype == "fines":
        columns = [
            {"key": "receipt_number", "label": "Receipt #"},
            {"key": "transaction_code", "label": "Transaction ID"},
            {"key": "student_id", "label": "Student ID"},
            {"key": "student_name", "label": "Student Name"},
            {"key": "book_title", "label": "Book Title"},
            {"key": "amount_paid", "label": "Amount Paid"},
            {"key": "payment_method", "label": "Method"},
            {"key": "recorded_by", "label": "Recorded By"},
            {"key": "paid_at", "label": "Payment Date"},
        ]
        range_start_dt = datetime.combine(resolved_from, time.min, tzinfo=timezone.utc)
        range_end_dt = datetime.combine(resolved_to, time.max, tzinfo=timezone.utc)
        payments = (
            FinePayment.query.options(
                joinedload(FinePayment.issue).joinedload(BookIssue.book),
                joinedload(FinePayment.student).joinedload(Student.user),
                joinedload(FinePayment.recorded_by),
            )
            .filter(FinePayment.paid_at >= range_start_dt, FinePayment.paid_at <= range_end_dt)
            .all()
        )

        for pay in payments:
            if cleaned_status and pay.payment_method.upper() != cleaned_status.upper():
                continue

            stu_code = pay.student.display_student_id if pay.student else f"STU-{pay.student_id}"
            stu_name = pay.student.user.full_name if pay.student and pay.student.user else "Unknown"
            tx_code = pay.issue.transaction_code if pay.issue else f"#{pay.book_issue_id}"
            book_title = pay.issue.book.title if pay.issue and pay.issue.book else "—"
            staff_name = pay.recorded_by.full_name if pay.recorded_by else "System"

            if cleaned_search:
                hay = f"{pay.receipt_number} {tx_code} {stu_code} {stu_name} {book_title}".lower()
                if cleaned_search not in hay:
                    continue

            rows.append(
                {
                    "id": pay.id,
                    "receipt_number": pay.receipt_number,
                    "transaction_code": tx_code,
                    "student_id": stu_code,
                    "student_name": stu_name,
                    "book_title": book_title,
                    "amount_paid": f"{pay.amount_decimal:.2f}",
                    "payment_method": pay.payment_method,
                    "recorded_by": staff_name,
                    "paid_at": pay.paid_at.strftime("%Y-%m-%d %H:%M") if pay.paid_at else "—",
                    "_amt_num": float(pay.amount_decimal),
                }
            )

        if cleaned_sort == "oldest":
            rows.sort(key=lambda r: (r["paid_at"], r["id"]))
        elif cleaned_sort == "fine_desc":
            rows.sort(key=lambda r: -r["_amt_num"])
        else:
            rows.sort(key=lambda r: (r["paid_at"], r["id"]), reverse=True)

        total_paid = sum(Decimal(r["amount_paid"]) for r in rows)
        summary_note = f"{len(rows)} receipt(s) | Total collected: {total_paid:.2f}"

    else:  # inventory
        columns = [
            {"key": "isbn", "label": "ISBN"},
            {"key": "title", "label": "Book Title"},
            {"key": "author", "label": "Author"},
            {"key": "category", "label": "Category"},
            {"key": "publication_year", "label": "Year"},
            {"key": "total_copies", "label": "Total Copies"},
            {"key": "available_copies", "label": "Available"},
            {"key": "issued_copies", "label": "Issued Now"},
            {"key": "borrows_in_range", "label": "Borrows (Period)"},
            {"key": "status", "label": "Status"},
        ]

        books = Book.query.options(joinedload(Book.category)).all()
        borrow_counts_rows = (
            db.session.query(BookIssue.book_id, func.count(BookIssue.id))
            .filter(BookIssue.issue_date >= resolved_from, BookIssue.issue_date <= resolved_to)
            .group_by(BookIssue.book_id)
            .all()
        )
        borrows_map = {int(bid): int(cnt) for bid, cnt in borrow_counts_rows}

        for b in books:
            status_val = "Available" if b.is_available else "Out of Stock"
            if cleaned_status == "AVAILABLE" and not b.is_available:
                continue
            if cleaned_status == "OUT_OF_STOCK" and b.is_available:
                continue

            cat_name = b.category.name if b.category else "Uncategorized"
            if cleaned_search:
                hay = f"{b.title} {b.author} {b.isbn} {cat_name}".lower()
                if cleaned_search not in hay:
                    continue

            rows.append(
                {
                    "id": b.id,
                    "isbn": b.isbn,
                    "title": b.title,
                    "author": b.author,
                    "category": cat_name,
                    "publication_year": b.publication_year,
                    "total_copies": b.total_copies,
                    "available_copies": b.available_copies,
                    "issued_copies": b.issued_copies,
                    "borrows_in_range": borrows_map.get(b.id, 0),
                    "status": status_val,
                }
            )

        if cleaned_sort == "title_asc":
            rows.sort(key=lambda r: r["title"].lower())
        elif cleaned_sort == "oldest":
            rows.sort(key=lambda r: r["id"])
        elif cleaned_sort == "fine_desc":
            rows.sort(key=lambda r: (-r["borrows_in_range"], r["title"].lower()))
        else:
            rows.sort(key=lambda r: (-r["borrows_in_range"], -r["total_copies"], r["title"].lower()))

        total_titles = len(rows)
        total_phys = sum(int(r["total_copies"]) for r in rows)
        summary_note = f"{total_titles} title(s) | {total_phys} physical copies"

    paged = _paginate_list(rows, page=page, per_page=per_page, paginate=paginate)
    return {
        "report_type": rtype,
        "title": REPORT_TYPES[rtype],
        "columns": columns,
        "rows": paged["rows"],
        "total_count": paged["total_count"],
        "page": paged["page"],
        "pages": paged["pages"],
        "has_prev": paged["has_prev"],
        "has_next": paged["has_next"],
        "summary_note": summary_note,
    }
