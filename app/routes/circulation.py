"""
Circulation Routes — Issue Book, Return Book, Borrowing Records, Overdue & Fines (Phase 5).

Accessible to authenticated ADMIN and LIBRARIAN users via `@staff_required`.
Students receive 403 Forbidden; unauthenticated visitors redirect to login.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import joinedload

from app.forms.circulation import FinePaymentForm, IssueBookForm, ReturnBookForm
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.library_rule import LibraryRule
from app.models.student import Student
from app.models.user import User
from app.services.circulation_service import (
    CirculationError,
    get_circulation_dashboard_stats,
    get_fine_management_overview,
    issue_book_transaction,
    query_active_issues_for_return,
    query_borrowing_records,
    record_fine_payment_transaction,
    return_book_transaction,
    sync_overdue_statuses,
)
from app.utils.decorators import staff_required
from app.utils.security import is_safe_redirect_url


circulation_bp = Blueprint("circulation", __name__, url_prefix="/circulation")


def _base_template_for_user() -> str:
    if current_user.is_authenticated and current_user.is_admin:
        return "admin/base_admin.html"
    return "librarian/base_librarian.html"


def _parse_optional_date(raw: str) -> Optional[date]:
    cleaned = (raw or "").strip()
    if not cleaned:
        return None
    try:
        return datetime.strptime(cleaned, "%Y-%m-%d").date()
    except ValueError:
        return None


def render_borrowing_records_page(active_page: str = "issue_return"):
    """Shared renderer for Borrowing Records & Circulation Hub (/circulation/ & /admin/issue-return)."""
    search = request.args.get("q", "", type=str).strip()
    status_filter = request.args.get("status", "", type=str).strip().upper()
    student_id = request.args.get("student_id", 0, type=int)
    book_id = request.args.get("book_id", 0, type=int)
    date_from_str = request.args.get("date_from", "", type=str).strip()
    date_to_str = request.args.get("date_to", "", type=str).strip()
    sort_by = request.args.get("sort", "newest", type=str).strip().lower()
    page = request.args.get("page", 1, type=int) or 1
    per_page = request.args.get("per_page", 12, type=int) or 12
    per_page = max(5, min(per_page, 50))

    date_from = _parse_optional_date(date_from_str)
    date_to = _parse_optional_date(date_to_str)
    if date_from_str and not date_from:
        flash("Invalid 'From Date' format; use YYYY-MM-DD.", "warning")
    if date_to_str and not date_to:
        flash("Invalid 'To Date' format; use YYYY-MM-DD.", "warning")

    stats = get_circulation_dashboard_stats()
    rules = LibraryRule.get_active_rules()
    pagination = query_borrowing_records(
        search=search,
        status_filter=status_filter,
        student_id=student_id or None,
        book_id=book_id or None,
        date_from=date_from,
        date_to=date_to,
        sort_by=sort_by,
        page=max(1, page),
        per_page=per_page,
    )

    students = (
        Student.query.join(User, Student.user_id == User.id)
        .options(joinedload(Student.user))
        .order_by(User.full_name.asc())
        .all()
    )
    books = Book.query.order_by(Book.title.asc()).all()

    return render_template(
        "circulation/records.html",
        base_template=_base_template_for_user(),
        user=current_user,
        active_page=active_page,
        stats=stats,
        rules=rules,
        records=pagination.items,
        pagination=pagination,
        students=students,
        books=books,
        search=search,
        selected_status=status_filter,
        selected_student_id=student_id,
        selected_book_id=book_id,
        date_from=date_from_str,
        date_to=date_to_str,
        selected_sort=sort_by,
        per_page=per_page,
        today=date.today(),
    )


@circulation_bp.route("/")
@circulation_bp.route("/records")
@login_required
@staff_required
def borrowing_records():
    """Complete Borrowing Records with search, status/student/book/date filters & pagination."""
    return render_borrowing_records_page(active_page="issue_return")


@circulation_bp.route("/issue", methods=["GET", "POST"])
@login_required
@staff_required
def issue_book():
    """Issue Book page with auto-populated student & book details and rule enforcement."""
    sync_overdue_statuses(actor_user=current_user)
    rules = LibraryRule.get_active_rules()
    form = IssueBookForm()

    if form.validate_on_submit():
        try:
            issue = issue_book_transaction(
                student_id=int(form.student_id.data),
                book_id=int(form.book_id.data),
                issued_by_user=current_user,
                issue_date=form.issue_date.data,
                due_date=form.due_date.data,
                remarks=form.remarks.data,
            )
            flash(
                f"Book '{issue.book.title}' issued to {issue.student.user.full_name} "
                f"({issue.transaction_code}). Due date: {issue.due_date.isoformat()}.",
                "success",
            )
            return redirect(url_for("circulation.transaction_detail", issue_id=issue.id))
        except CirculationError as exc:
            flash(str(exc), "danger")
        except SQLAlchemyError as exc:
            from app import db

            db.session.rollback()
            current_app.logger.error("Issue transaction DB error: %s", type(exc).__name__)
            flash("Unable to complete book issue due to a database error. Please try again.", "danger")

    active_students = (
        Student.query.join(User, Student.user_id == User.id)
        .options(joinedload(Student.user))
        .filter(User.role == User.ROLE_STUDENT, User.is_active.is_(True))
        .order_by(User.full_name.asc())
        .all()
    )
    available_books = (
        Book.query.filter(Book.available_copies > 0)
        .order_by(Book.title.asc())
        .all()
    )

    students_meta = {}
    for s in active_students:
        active_loans = BookIssue.query.filter(
            BookIssue.student_id == s.id,
            BookIssue.return_date.is_(None),
            BookIssue.status != BookIssue.STATUS_RETURNED,
        ).count()
        students_meta[str(s.id)] = {
            "student_id": s.display_student_id,
            "full_name": s.user.full_name,
            "email": s.user.email,
            "roll_number": s.roll_number,
            "department": s.department,
            "active_loans": active_loans,
        }

    books_meta = {
        str(b.id): {
            "title": b.title,
            "isbn": b.isbn,
            "author": b.author,
            "available_copies": b.available_copies,
            "total_copies": b.total_copies,
        }
        for b in available_books
    }

    return render_template(
        "circulation/issue.html",
        base_template=_base_template_for_user(),
        user=current_user,
        active_page="issue_book",
        form=form,
        rules=rules,
        students_meta=students_meta,
        books_meta=books_meta,
    )


@circulation_bp.route("/return")
@login_required
@staff_required
def return_book():
    """Dedicated Return Book page searching active loans by Student ID, Name, or ISBN."""
    search = request.args.get("q", "", type=str).strip()
    active_issues = query_active_issues_for_return(search=search)
    rules = LibraryRule.get_active_rules()
    return_form = ReturnBookForm()

    return render_template(
        "circulation/return.html",
        base_template=_base_template_for_user(),
        user=current_user,
        active_page="return_book",
        search=search,
        active_issues=active_issues,
        rules=rules,
        return_form=return_form,
        today=date.today(),
    )


@circulation_bp.route("/overdue")
@login_required
@staff_required
def overdue_books():
    """Dedicated Overdue Books management page with dynamic overdue days & fines."""
    search = request.args.get("q", "", type=str).strip()
    sort_by = request.args.get("sort", "newest", type=str).strip().lower()
    page = request.args.get("page", 1, type=int) or 1
    per_page = request.args.get("per_page", 12, type=int) or 12
    per_page = max(5, min(per_page, 50))
    rules = LibraryRule.get_active_rules()
    pagination = query_borrowing_records(
        search=search,
        overdue_only=True,
        sort_by=sort_by,
        page=max(1, page),
        per_page=per_page,
    )
    stats = get_circulation_dashboard_stats()
    return_form = ReturnBookForm()

    return render_template(
        "circulation/overdue.html",
        base_template=_base_template_for_user(),
        user=current_user,
        active_page="overdue_books",
        records=pagination.items,
        pagination=pagination,
        search=search,
        selected_sort=sort_by,
        per_page=per_page,
        rules=rules,
        stats=stats,
        return_form=return_form,
        today=date.today(),
    )


@circulation_bp.route("/fines")
@login_required
@staff_required
def manage_fines():
    """Overdue Fine Management dashboard with outstanding balances & payment history."""
    search = request.args.get("q", "", type=str).strip()
    status_filter = request.args.get("status", "all", type=str).strip().lower()
    sort_by = request.args.get("sort", "outstanding_desc", type=str).strip().lower()
    page = request.args.get("page", 1, type=int) or 1
    per_page = request.args.get("per_page", 15, type=int) or 15
    per_page = max(5, min(per_page, 50))

    overview = get_fine_management_overview(
        search=search,
        status_filter=status_filter,
        sort_by=sort_by,
        page=max(1, page),
        per_page=per_page,
    )
    payment_form = FinePaymentForm()

    return render_template(
        "circulation/fines.html",
        base_template=_base_template_for_user(),
        user=current_user,
        active_page="fines",
        overview=overview,
        payment_form=payment_form,
        search=search,
        selected_status=status_filter,
        selected_sort=sort_by,
        per_page=per_page,
    )


@circulation_bp.route("/<int:issue_id>")
@login_required
@staff_required
def transaction_detail(issue_id: int):
    """Complete details of a borrowing transaction including fine breakdown & payments."""
    sync_overdue_statuses(actor_user=current_user)
    issue = (
        BookIssue.query.options(
            joinedload(BookIssue.student).joinedload(Student.user),
            joinedload(BookIssue.book),
            joinedload(BookIssue.issued_by),
            joinedload(BookIssue.returned_by),
        )
        .filter(BookIssue.id == issue_id)
        .first_or_404()
    )

    rules = LibraryRule.get_active_rules()
    today = date.today()
    overdue_days = issue.overdue_days(as_of=today)
    computed_fine = issue.computed_fine(as_of=today, fine_rate=rules.fine_rate_decimal)
    paid_amount = issue.paid_amount
    outstanding_fine = issue.outstanding_fine(as_of=today, fine_rate=rules.fine_rate_decimal)
    payments = issue.fine_payments.order_by(None).all()

    return_form = ReturnBookForm()
    payment_form = FinePaymentForm()
    if outstanding_fine > Decimal("0.00"):
        payment_form.amount_paid.data = outstanding_fine

    return render_template(
        "circulation/detail.html",
        base_template=_base_template_for_user(),
        user=current_user,
        active_page="issue_return",
        issue=issue,
        rules=rules,
        overdue_days=overdue_days,
        computed_fine=computed_fine,
        paid_amount=paid_amount,
        outstanding_fine=outstanding_fine,
        payments=payments,
        return_form=return_form,
        payment_form=payment_form,
        effective_status=issue.effective_status(as_of=today),
    )


@circulation_bp.route("/<int:issue_id>/return", methods=["POST"])
@login_required
@staff_required
def process_return(issue_id: int):
    """Process book return transactionally and update available copies."""
    form = ReturnBookForm()
    return_dt = date.today()
    remarks = request.form.get("remarks", "").strip() or None

    if request.form.get("return_date"):
        parsed = _parse_optional_date(request.form.get("return_date", ""))
        if not parsed:
            flash("Invalid return date format. Please select a valid date.", "danger")
            return redirect(request.referrer or url_for("circulation.return_book"))
        return_dt = parsed

    try:
        issue = return_book_transaction(
            issue_id=issue_id,
            returned_by_user=current_user,
            return_date=return_dt,
            remarks=remarks,
        )
        flash(
            f"Book '{issue.book.title}' returned successfully ({issue.transaction_code}). "
            + (
                f"Overdue fine assessed: {issue.fine_amount:.2f}."
                if (issue.fine_amount or 0) > 0
                else "No overdue fine."
            ),
            "success",
        )
    except CirculationError as exc:
        flash(str(exc), "danger")
    except SQLAlchemyError as exc:
        from app import db

        db.session.rollback()
        current_app.logger.error("Return transaction DB error: %s", type(exc).__name__)
        flash("Unable to process return due to a database error. Please try again.", "danger")

    next_target = request.form.get("next", "").strip()
    if is_safe_redirect_url(
        next_target,
        host_url=request.host_url,
        allowed_prefixes=("/circulation", "/admin/issue-return"),
    ):
        return redirect(next_target)
    return redirect(url_for("circulation.transaction_detail", issue_id=issue_id))


@circulation_bp.route("/<int:issue_id>/pay-fine", methods=["POST"])
@login_required
@staff_required
def record_fine_payment(issue_id: int):
    """Record a fine payment for a borrowing transaction."""
    form = FinePaymentForm()
    next_target = request.form.get("next", "").strip()
    fallback_url = (
        next_target
        if is_safe_redirect_url(
            next_target,
            host_url=request.host_url,
            allowed_prefixes=("/circulation",),
        )
        else url_for("circulation.transaction_detail", issue_id=issue_id)
    )

    if not form.validate_on_submit():
        for errs in form.errors.values():
            for msg in errs:
                flash(msg, "danger")
        return redirect(fallback_url)

    try:
        payment = record_fine_payment_transaction(
            issue_id=issue_id,
            amount_paid=form.amount_paid.data,
            payment_method=form.payment_method.data,
            recorded_by_user=current_user,
            notes=form.notes.data,
        )
        flash(
            f"Fine payment of {payment.amount_decimal:.2f} recorded "
            f"(Receipt: {payment.receipt_number}).",
            "success",
        )
    except CirculationError as exc:
        flash(str(exc), "danger")
    except SQLAlchemyError as exc:
        from app import db

        db.session.rollback()
        current_app.logger.error("Fine payment DB error: %s", type(exc).__name__)
        flash("Unable to record fine payment due to a database error. Please try again.", "danger")

    return redirect(fallback_url)
