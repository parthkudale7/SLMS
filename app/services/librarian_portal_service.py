"""
Librarian Portal Service Layer (Phase 8).

Computes real-time daily operational metrics for the Librarian Dashboard
and scoped own-activity log queries without duplicating existing tables.
"""

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_

from app import db
from app.models.activity_log import ActivityLog
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.library_rule import LibraryRule
from app.models.student import Student
from app.models.user import User
from app.services.circulation_service import sync_overdue_statuses


def get_librarian_dashboard_metrics() -> dict[str, Any]:
    """Compute all 8 live database metrics for the Librarian Dashboard."""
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
    available_books = int(book_totals[2] or 0)
    available_titles = Book.query.filter(Book.available_copies > 0).count()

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

    active_loans = BookIssue.query.filter(
        BookIssue.return_date.is_(None),
        BookIssue.status != BookIssue.STATUS_RETURNED,
    ).all()
    currently_issued = len(active_loans)
    overdue_books = sum(1 for tx in active_loans if tx.due_date and tx.due_date < today)
    pending_returns = currently_issued  # All active unreturned copies awaiting return
    due_today_count = sum(1 for tx in active_loans if tx.due_date == today)

    todays_issued = BookIssue.query.filter(BookIssue.issue_date == today).count()
    todays_returned = BookIssue.query.filter(BookIssue.return_date == today).count()

    outstanding_fines = Decimal("0.00")
    for tx in BookIssue.query.all():
        outstanding_fines += tx.outstanding_fine(as_of=today, fine_rate=rules.fine_rate_decimal)

    return {
        "total_books": total_books,
        "total_copies": total_copies,
        "available_books": available_books,
        "available_titles": available_titles,
        "currently_issued": currently_issued,
        "total_students": int(total_students),
        "active_students": int(active_students),
        "overdue_books": overdue_books,
        "pending_returns": pending_returns,
        "due_today_count": due_today_count,
        "todays_issued": todays_issued,
        "todays_returned": todays_returned,
        "outstanding_fines": f"{outstanding_fines:.2f}",
        "max_borrow_limit": rules.max_books_per_student,
        "daily_fine_rate": f"{rules.fine_rate_decimal:.2f}",
    }


def query_librarian_own_activity(
    user_id: int,
    search: str = "",
    action_filter: str = "",
    page: int = 1,
    per_page: int = 15,
):
    """Query ActivityLog entries strictly belonging to the logged-in librarian."""
    query = ActivityLog.query.filter(ActivityLog.user_id == user_id)

    cleaned_q = (search or "").strip()
    if cleaned_q:
        pattern = f"%{cleaned_q}%"
        query = query.filter(
            or_(
                ActivityLog.action.ilike(pattern),
                ActivityLog.description.ilike(pattern),
            )
        )

    cleaned_action = (action_filter or "").strip().upper()
    if cleaned_action:
        query = query.filter(ActivityLog.action == cleaned_action)

    return query.order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc()).paginate(
        page=max(1, page),
        per_page=per_page,
        error_out=False,
    )
