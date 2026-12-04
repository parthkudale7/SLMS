"""
Student Portal Service Layer (Phase 7).

All queries are strictly scoped to the authenticated `Student` record (`student.id`),
reusing existing SQLAlchemy models without creating duplicate tables.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Optional

from sqlalchemy import or_
from sqlalchemy.orm import joinedload

from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.category import Category
from app.models.fine_payment import FinePayment
from app.models.library_rule import LibraryRule
from app.models.student import Student
from app.services.circulation_service import sync_overdue_statuses


def get_student_dashboard_data(student: Student) -> dict[str, Any]:
    """Compute live dashboard KPI metrics scoped strictly to `student`."""
    sync_overdue_statuses()
    today = date.today()
    rules = LibraryRule.get_active_rules()

    issues = (
        BookIssue.query.options(joinedload(BookIssue.book))
        .filter(BookIssue.student_id == student.id)
        .order_by(BookIssue.issue_date.desc(), BookIssue.id.desc())
        .all()
    )

    currently_borrowed = 0
    returned_books = 0
    overdue_books = 0
    outstanding_fines = Decimal("0.00")
    paid_fines = Decimal("0.00")
    recent_loans = []

    for tx in issues:
        eff_status = tx.effective_status(as_of=today)
        fine_val = tx.computed_fine(as_of=today, fine_rate=rules.fine_rate_decimal)
        paid_val = tx.paid_amount
        unpaid_val = max(Decimal("0.00"), fine_val - paid_val).quantize(Decimal("0.01"))

        outstanding_fines += unpaid_val
        paid_fines += paid_val

        if eff_status == BookIssue.STATUS_RETURNED:
            returned_books += 1
        else:
            currently_borrowed += 1
            if eff_status == BookIssue.STATUS_OVERDUE:
                overdue_books += 1

        if len(recent_loans) < 5:
            recent_loans.append(
                {
                    "id": tx.id,
                    "transaction_code": tx.transaction_code,
                    "book_id": tx.book_id,
                    "book_title": tx.book.title if tx.book else f"Book #{tx.book_id}",
                    "book_author": tx.book.author if tx.book else "",
                    "isbn": tx.book.isbn if tx.book else "—",
                    "issue_date": tx.issue_date.isoformat(),
                    "due_date": tx.due_date.isoformat(),
                    "return_date": tx.return_date.isoformat() if tx.return_date else None,
                    "status": eff_status,
                    "overdue_days": tx.overdue_days(as_of=today),
                    "fine": f"{fine_val:.2f}",
                    "unpaid_fine": f"{unpaid_val:.2f}",
                }
            )

    return {
        "total_borrowed": len(issues),
        "currently_borrowed": currently_borrowed,
        "returned_books": returned_books,
        "overdue_books": overdue_books,
        "outstanding_fines": f"{outstanding_fines:.2f}",
        "total_fines_paid": f"{paid_fines:.2f}",
        "max_borrow_limit": rules.max_books_per_student,
        "daily_fine_rate": f"{rules.fine_rate_decimal:.2f}",
        "recent_loans": recent_loans,
    }


def browse_catalog_books(
    search: str = "",
    category_id: Optional[int] = None,
    availability: str = "",
    page: int = 1,
    per_page: int = 12,
):
    """Query public-safe library catalog books for student browsing."""
    query = Book.query.join(Category, Book.category_id == Category.id).options(joinedload(Book.category))

    cleaned = (search or "").strip()
    if cleaned:
        pattern = f"%{cleaned}%"
        query = query.filter(
            or_(
                Book.title.ilike(pattern),
                Book.author.ilike(pattern),
                Book.isbn.ilike(pattern),
            )
        )

    if category_id and category_id > 0:
        query = query.filter(Book.category_id == category_id)

    cleaned_avail = (availability or "").strip().lower()
    if cleaned_avail == "available":
        query = query.filter(Book.available_copies > 0)
    elif cleaned_avail == "unavailable":
        query = query.filter(Book.available_copies <= 0)

    return query.order_by(Book.title.asc(), Book.id.desc()).paginate(
        page=max(1, page),
        per_page=per_page,
        error_out=False,
    )


def get_student_borrowing_history(
    student: Student,
    status_filter: str = "",
    search: str = "",
    sort_by: str = "newest",
    page: int = 1,
    per_page: int = 12,
) -> dict[str, Any]:
    """Return searchable, sortable, paginated borrowing records strictly for `student`."""
    import math as _math
    from app.services.smart_search_service import SmartPagination

    sync_overdue_statuses()
    today = date.today()
    rules = LibraryRule.get_active_rules()
    cleaned_filter = (status_filter or "").strip().upper()
    cleaned_q = (search or "").strip().lower()
    sort_key = (sort_by or "newest").strip().lower()
    safe_per_page = min(max(1, int(per_page or 12)), 50)

    issues = (
        BookIssue.query.options(joinedload(BookIssue.book))
        .filter(BookIssue.student_id == student.id)
        .order_by(BookIssue.issue_date.desc(), BookIssue.id.desc())
        .all()
    )

    current_loans = []
    past_history = []
    all_records = []

    for tx in issues:
        eff_status = tx.effective_status(as_of=today)
        days_late = tx.overdue_days(as_of=today)
        fine_val = tx.computed_fine(as_of=today, fine_rate=rules.fine_rate_decimal)
        unpaid_val = tx.outstanding_fine(as_of=today, fine_rate=rules.fine_rate_decimal)

        item = {
            "id": tx.id,
            "transaction_code": tx.transaction_code,
            "book_id": tx.book_id,
            "book_title": tx.book.title if tx.book else f"Book #{tx.book_id}",
            "book_author": tx.book.author if tx.book else "",
            "isbn": tx.book.isbn if tx.book else "—",
            "issue_date": tx.issue_date.isoformat(),
            "due_date": tx.due_date.isoformat(),
            "return_date": tx.return_date.isoformat() if tx.return_date else None,
            "status": eff_status,
            "overdue_days": days_late,
            "fine": f"{fine_val:.2f}",
            "unpaid_fine": f"{unpaid_val:.2f}",
            "remarks": tx.remarks,
        }

        if tx.is_returned:
            past_history.append(item)
        else:
            current_loans.append(item)

        if cleaned_filter and cleaned_filter != eff_status:
            continue
        if cleaned_q:
            haystack = f"{item['transaction_code']} {item['book_title']} {item['book_author']} {item['isbn']}".lower()
            if cleaned_q not in haystack:
                continue
        all_records.append(item)

    if sort_key == "oldest":
        all_records.sort(key=lambda r: (r["issue_date"], r["id"]))
    elif sort_key == "due_asc":
        all_records.sort(key=lambda r: (r["due_date"], -r["id"]))
    elif sort_key == "title_asc":
        all_records.sort(key=lambda r: (r["book_title"].lower(), -r["id"]))
    elif sort_key == "title_desc":
        all_records.sort(key=lambda r: r["book_title"].lower(), reverse=True)

    total_filtered = len(all_records)
    pages = max(1, _math.ceil(total_filtered / safe_per_page)) if total_filtered > 0 else 1
    curr_page = min(max(1, page), pages)
    sliced = all_records[(curr_page - 1) * safe_per_page : curr_page * safe_per_page]
    pagination = SmartPagination(sliced, curr_page, safe_per_page, total_filtered)

    return {
        "current_loans": current_loans,
        "past_history": past_history,
        "filtered_records": sliced,
        "filtered_total": total_filtered,
        "pagination": pagination,
        "total_count": len(issues),
    }


def get_student_fines_summary(student: Student) -> dict[str, Any]:
    """Return itemized fines, reasons, and payment receipts strictly for `student`."""
    sync_overdue_statuses()
    today = date.today()
    rules = LibraryRule.get_active_rules()

    issues = (
        BookIssue.query.options(joinedload(BookIssue.book))
        .filter(BookIssue.student_id == student.id)
        .order_by(BookIssue.due_date.desc(), BookIssue.id.desc())
        .all()
    )

    fine_items = []
    outstanding_total = Decimal("0.00")
    assessed_total = Decimal("0.00")

    for tx in issues:
        computed = tx.computed_fine(as_of=today, fine_rate=rules.fine_rate_decimal)
        paid = tx.paid_amount
        outstanding = max(Decimal("0.00"), computed - paid).quantize(Decimal("0.01"))
        days_late = tx.overdue_days(as_of=today)
        eff_status = tx.effective_status(as_of=today)

        if computed > Decimal("0.00") or paid > Decimal("0.00"):
            assessed_total += computed
            outstanding_total += outstanding
            reason = (
                f"Overdue by {days_late} day(s) @ {rules.fine_rate_decimal:.2f}/day"
                if days_late > 0
                else "Late return fine assessment"
            )
            fine_items.append(
                {
                    "transaction_code": tx.transaction_code,
                    "book_id": tx.book_id,
                    "book_title": tx.book.title if tx.book else f"Book #{tx.book_id}",
                    "due_date": tx.due_date.isoformat(),
                    "return_date": tx.return_date.isoformat() if tx.return_date else None,
                    "overdue_days": days_late,
                    "fine_amount": f"{computed:.2f}",
                    "paid_amount": f"{paid:.2f}",
                    "outstanding_amount": f"{outstanding:.2f}",
                    "is_settled": outstanding <= Decimal("0.00"),
                    "loan_status": eff_status,
                    "reason": reason,
                }
            )

    payments = (
        FinePayment.query.options(joinedload(FinePayment.issue).joinedload(BookIssue.book))
        .filter(FinePayment.student_id == student.id)
        .order_by(FinePayment.paid_at.desc(), FinePayment.id.desc())
        .all()
    )

    paid_total = Decimal("0.00")
    payment_history = []
    for pay in payments:
        paid_total += pay.amount_decimal
        payment_history.append(
            {
                "receipt_number": pay.receipt_number,
                "transaction_code": pay.issue.transaction_code if pay.issue else f"#{pay.book_issue_id}",
                "book_title": pay.issue.book.title if pay.issue and pay.issue.book else "—",
                "amount_paid": f"{pay.amount_decimal:.2f}",
                "payment_method": pay.payment_method,
                "paid_at": pay.paid_at.strftime("%Y-%m-%d %H:%M UTC") if pay.paid_at else "—",
                "notes": pay.notes,
            }
        )

    return {
        "outstanding_total": f"{outstanding_total:.2f}",
        "has_outstanding": outstanding_total > Decimal("0.00"),
        "assessed_total": f"{assessed_total:.2f}",
        "paid_total": f"{paid_total:.2f}",
        "fine_items": fine_items,
        "payment_history": payment_history,
        "daily_rate": f"{rules.fine_rate_decimal:.2f}",
    }


def get_student_notifications(student: Student, filter_tab: str = "all") -> dict[str, Any]:
    """
    Delegate to the Phase 9.5 persisted Smart Notification Center scoped strictly to `student`.
    """
    from app.services.notification_service import get_student_notification_center

    return get_student_notification_center(student, filter_tab=filter_tab)
