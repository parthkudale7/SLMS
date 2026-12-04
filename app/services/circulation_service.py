"""
Circulation Service Layer — Issue, Return, Overdue Detection, Fines & Borrowing Rules (Phase 5).

Uses database transactions and server-side validation to preserve copy inventory
invariants and prevent duplicate returns, duplicate fine payments, or limit violations.
"""

from datetime import date, datetime, time
from decimal import Decimal
from typing import Optional
import uuid

from sqlalchemy import func, or_
from sqlalchemy.orm import joinedload

from app import db
from app.models.activity_log import ActivityLog
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.fine_payment import FinePayment
from app.models.library_rule import LibraryRule
from app.models.student import Student
from app.models.user import User
from app.services.audit_service import record_activity
from app.services.notification_service import (
    notify_book_issued,
    notify_book_returned,
    notify_fine_payment_recorded,
    notify_issue_overdue_and_fine,
)


class CirculationError(ValueError):
    """Domain validation error raised when a circulation invariant fails."""


def sync_overdue_statuses(
    as_of: Optional[date] = None,
    actor_user: Optional[User] = None,
) -> int:
    """
    Automatically detect overdue loans by comparing `due_date` against `today`.
    - Marks active loans with `due_date < today` as OVERDUE and logs the transition once.
    - Ensures returned loans are never marked as OVERDUE.
    Returns count of records transitioned to OVERDUE.
    """
    ref_date = as_of or date.today()
    transitioned = 0

    # 1. Heal any returned record that might still hold OVERDUE status
    stale_returned = BookIssue.query.filter(
        BookIssue.return_date.isnot(None),
        BookIssue.status != BookIssue.STATUS_RETURNED,
    ).all()
    for tx in stale_returned:
        tx.status = BookIssue.STATUS_RETURNED

    # 2. Promote newly overdue active loans
    newly_overdue = (
        BookIssue.query.options(joinedload(BookIssue.book), joinedload(BookIssue.student))
        .filter(
            BookIssue.return_date.is_(None),
            BookIssue.status == BookIssue.STATUS_ISSUED,
            BookIssue.due_date < ref_date,
        )
        .all()
    )

    for tx in newly_overdue:
        tx.status = BookIssue.STATUS_OVERDUE
        transitioned += 1
        book_label = tx.book.title if tx.book else f"Book #{tx.book_id}"
        stu_label = tx.student.display_student_id if tx.student else f"Student #{tx.student_id}"
        record_activity(
            action=ActivityLog.ACTION_BOOK_MARKED_OVERDUE,
            description=(
                f"Loan {tx.transaction_code} ('{book_label}' to {stu_label}) "
                f"automatically marked OVERDUE (due {tx.due_date.isoformat()})."
            ),
            user=actor_user,
            actor_name=actor_user.full_name if actor_user else "System Scheduler",
            actor_email=actor_user.email if actor_user else "system@slms.local",
            role=actor_user.role if actor_user else "SYSTEM",
            status=ActivityLog.STATUS_SUCCESS,
            related_record_type="BookIssue",
            related_record_id=tx.id,
            commit=False,
        )
        notify_issue_overdue_and_fine(tx, as_of=ref_date, commit=False)

    if stale_returned or newly_overdue:
        db.session.commit()

    return transitioned


def issue_book_transaction(
    student_id: int,
    book_id: int,
    issued_by_user: User,
    issue_date: Optional[date] = None,
    due_date: Optional[date] = None,
    remarks: Optional[str] = None,
) -> BookIssue:
    """
    Atomically issue a book copy to an active student after enforcing all library rules.
    """
    effective_issue_date = issue_date or date.today()
    rules = LibraryRule.get_active_rules()

    if due_date is None:
        from datetime import timedelta

        effective_due_date = effective_issue_date + timedelta(days=rules.default_borrow_days)
    else:
        effective_due_date = due_date

    if effective_issue_date > date.today():
        raise CirculationError("Issue date cannot be in the future.")
    if effective_due_date < effective_issue_date:
        raise CirculationError("Due date cannot be earlier than the issue date.")

    student = (
        Student.query.options(joinedload(Student.user))
        .filter(Student.id == student_id)
        .first()
    )
    if not student or not student.user or student.user.role != User.ROLE_STUDENT:
        raise CirculationError("Selected student record was not found.")
    if not student.user.is_active:
        raise CirculationError(
            f"Cannot issue books to '{student.user.full_name}': student account is inactive."
        )

    active_loans_count = BookIssue.query.filter(
        BookIssue.student_id == student.id,
        BookIssue.return_date.is_(None),
        BookIssue.status != BookIssue.STATUS_RETURNED,
    ).count()
    if active_loans_count >= rules.max_books_per_student:
        raise CirculationError(
            f"Borrowing limit reached: '{student.user.full_name}' already has "
            f"{active_loans_count} active loan(s) (maximum allowed: {rules.max_books_per_student})."
        )

    book = (
        db.session.query(Book)
        .filter(Book.id == book_id)
        .with_for_update()
        .first()
    )
    if not book:
        raise CirculationError("Selected book was not found.")
    if (book.available_copies or 0) <= 0:
        raise CirculationError(f"Cannot issue '{book.title}': no available copies remaining.")

    initial_status = (
        BookIssue.STATUS_OVERDUE
        if effective_due_date < date.today()
        else BookIssue.STATUS_ISSUED
    )

    issue = BookIssue(
        transaction_code=f"TMP-{uuid.uuid4().hex[:16].upper()}",
        student_id=student.id,
        book_id=book.id,
        issued_by_user_id=issued_by_user.id if issued_by_user else None,
        issue_date=effective_issue_date,
        due_date=effective_due_date,
        return_date=None,
        status=initial_status,
        daily_fine_rate=rules.fine_rate_decimal,
        fine_amount=Decimal("0.00"),
        remarks=(remarks or "").strip() or None,
    )

    try:
        book.available_copies = int(book.available_copies) - 1
        db.session.add(issue)
        db.session.flush()
        issue.transaction_code = f"TXN-{issue.id:06d}"

        record_activity(
            action=ActivityLog.ACTION_BOOK_ISSUED,
            description=(
                f"Issued '{book.title}' (ISBN: {book.isbn}) to "
                f"{student.user.full_name} ({student.display_student_id}), due {effective_due_date.isoformat()} "
                f"[{issue.transaction_code}]."
            ),
            user=issued_by_user,
            status=ActivityLog.STATUS_SUCCESS,
            related_record_type="BookIssue",
            related_record_id=issue.id,
            commit=False,
        )
        notify_book_issued(issue, commit=False)

        if initial_status == BookIssue.STATUS_OVERDUE:
            notify_issue_overdue_and_fine(issue, as_of=date.today(), commit=False)
            record_activity(
                action=ActivityLog.ACTION_BOOK_MARKED_OVERDUE,
                description=(
                    f"Loan {issue.transaction_code} ('{book.title}' to {student.display_student_id}) "
                    f"marked OVERDUE immediately (due {effective_due_date.isoformat()})."
                ),
                user=issued_by_user,
                status=ActivityLog.STATUS_SUCCESS,
                related_record_type="BookIssue",
                related_record_id=issue.id,
                commit=False,
            )

        db.session.commit()
        return issue
    except Exception:
        db.session.rollback()
        raise


def return_book_transaction(
    issue_id: int,
    returned_by_user: User,
    return_date: Optional[date] = None,
    remarks: Optional[str] = None,
) -> BookIssue:
    """
    Atomically process a book return:
    - Rejects duplicate return attempts.
    - Computes overdue days & freezes final fine using configured daily fine rate.
    - Increments book available_copies within the same DB transaction.
    """
    effective_return_date = return_date or date.today()
    if effective_return_date > date.today():
        raise CirculationError("Return date cannot be in the future.")

    issue = (
        db.session.query(BookIssue)
        .filter(BookIssue.id == issue_id)
        .with_for_update()
        .first()
    )
    if not issue:
        raise CirculationError("Borrowing transaction not found.")
    if issue.is_returned:
        raise CirculationError(
            f"Transaction {issue.transaction_code} has already been returned."
        )
    if effective_return_date < issue.issue_date:
        raise CirculationError("Return date cannot be earlier than the issue date.")

    book = (
        db.session.query(Book)
        .filter(Book.id == issue.book_id)
        .with_for_update()
        .first()
    )
    if not book:
        raise CirculationError("Linked book record was not found.")

    rules = LibraryRule.get_active_rules()
    overdue_days = max(0, (effective_return_date - issue.due_date).days)
    final_fine = (Decimal(overdue_days) * rules.fine_rate_decimal).quantize(Decimal("0.01"))

    try:
        issue.return_date = effective_return_date
        issue.status = BookIssue.STATUS_RETURNED
        issue.returned_by_user_id = returned_by_user.id if returned_by_user else None
        issue.daily_fine_rate = rules.fine_rate_decimal
        issue.fine_amount = final_fine
        if remarks and remarks.strip():
            existing_remarks = (issue.remarks or "").strip()
            issue.remarks = (
                f"{existing_remarks} | Return note: {remarks.strip()}"
                if existing_remarks
                else f"Return note: {remarks.strip()}"
            )[:255]

        book.available_copies = min(int(book.total_copies), int(book.available_copies or 0) + 1)

        student = db.session.query(Student).options(joinedload(Student.user)).filter(Student.id == issue.student_id).first()
        stu_name = student.user.full_name if student and student.user else f"Student #{issue.student_id}"

        fine_note = f" Fine assessed: {final_fine:.2f} ({overdue_days} overdue day(s))." if final_fine > 0 else ""
        record_activity(
            action=ActivityLog.ACTION_BOOK_RETURNED,
            description=(
                f"Returned '{book.title}' from {stu_name} [{issue.transaction_code}] "
                f"on {effective_return_date.isoformat()}.{fine_note}"
            ),
            user=returned_by_user,
            status=ActivityLog.STATUS_SUCCESS,
            related_record_type="BookIssue",
            related_record_id=issue.id,
            commit=False,
        )
        notify_book_returned(
            issue,
            fine_amount=final_fine,
            overdue_days=overdue_days,
            commit=False,
        )

        db.session.commit()
        return issue
    except Exception:
        db.session.rollback()
        raise


def record_fine_payment_transaction(
    issue_id: int,
    amount_paid: Decimal,
    payment_method: str,
    recorded_by_user: User,
    notes: Optional[str] = None,
) -> FinePayment:
    """
    Record a verified overdue fine payment against a borrowing transaction.
    Blocks duplicate/zero/over-payments.
    """
    sync_overdue_statuses(actor_user=recorded_by_user)

    issue = (
        db.session.query(BookIssue)
        .options(joinedload(BookIssue.book), joinedload(BookIssue.student).joinedload(Student.user))
        .filter(BookIssue.id == issue_id)
        .with_for_update()
        .first()
    )
    if not issue:
        raise CirculationError("Borrowing transaction not found.")

    outstanding = issue.outstanding_fine()
    if outstanding <= Decimal("0.00"):
        raise CirculationError(
            f"No outstanding fine balance remains for transaction {issue.transaction_code}."
        )

    try:
        amount = Decimal(str(amount_paid)).quantize(Decimal("0.01"))
    except Exception as exc:
        raise CirculationError("Invalid payment amount.") from exc

    if amount <= Decimal("0.00"):
        raise CirculationError("Payment amount must be greater than zero.")
    if amount > outstanding:
        raise CirculationError(
            f"Payment amount ({amount:.2f}) exceeds outstanding fine ({outstanding:.2f})."
        )

    cleaned_method = (payment_method or "Cash").strip()
    if cleaned_method not in FinePayment.METHODS:
        raise CirculationError("Invalid payment method selected.")

    payment = FinePayment(
        book_issue_id=issue.id,
        student_id=issue.student_id,
        recorded_by_user_id=recorded_by_user.id if recorded_by_user else None,
        amount_paid=amount,
        payment_method=cleaned_method,
        receipt_number=f"TMP-{uuid.uuid4().hex[:16].upper()}",
        notes=(notes or "").strip() or None,
    )

    try:
        db.session.add(payment)
        db.session.flush()
        payment.receipt_number = f"RCPT-{payment.id:06d}"

        stu_name = (
            issue.student.user.full_name
            if issue.student and issue.student.user
            else f"Student #{issue.student_id}"
        )
        record_activity(
            action=ActivityLog.ACTION_FINE_PAYMENT_RECORDED,
            description=(
                f"Recorded fine payment of {amount:.2f} via {cleaned_method} "
                f"for {stu_name} on {issue.transaction_code} [{payment.receipt_number}]."
            ),
            user=recorded_by_user,
            status=ActivityLog.STATUS_SUCCESS,
            related_record_type="FinePayment",
            related_record_id=payment.id,
            commit=False,
        )
        notify_fine_payment_recorded(
            issue,
            payment,
            remaining_unpaid=max(Decimal("0.00"), outstanding - amount),
            commit=False,
        )

        db.session.commit()
        return payment
    except Exception:
        db.session.rollback()
        raise


def get_circulation_dashboard_stats() -> dict:
    """Compute real-time circulation & fine metrics from the database."""
    sync_overdue_statuses()
    today = date.today()
    rules = LibraryRule.get_active_rules()

    total_issued = BookIssue.query.count()
    active_issues = BookIssue.query.filter(
        BookIssue.return_date.is_(None),
        BookIssue.status != BookIssue.STATUS_RETURNED,
    ).all()
    currently_issued = len(active_issues)

    overdue_count = sum(1 for tx in active_issues if tx.due_date and tx.due_date < today)
    todays_returns = BookIssue.query.filter(BookIssue.return_date == today).count()

    # Compute total fines assessed & collected accurately
    all_issues = BookIssue.query.all()
    total_outstanding_fines = Decimal("0.00")
    for tx in all_issues:
        total_outstanding_fines += tx.outstanding_fine(as_of=today, fine_rate=rules.fine_rate_decimal)

    total_collected_fines = Decimal(
        str(db.session.query(func.coalesce(func.sum(FinePayment.amount_paid), 0)).scalar() or 0)
    ).quantize(Decimal("0.01"))

    return {
        "total_issued": total_issued,
        "currently_issued": currently_issued,
        "overdue_books": overdue_count,
        "todays_returns": todays_returns,
        "outstanding_fines": total_outstanding_fines.quantize(Decimal("0.01")),
        "collected_fines": total_collected_fines,
        "fine_per_day": rules.fine_rate_decimal,
    }


def query_borrowing_records(
    search: str = "",
    status_filter: str = "",
    student_id: Optional[int] = None,
    book_id: Optional[int] = None,
    date_from: Optional[date] = None,
    date_to: Optional[date] = None,
    overdue_only: bool = False,
    sort_by: str = "newest",
    page: int = 1,
    per_page: int = 12,
):
    """Query filtered and paginated borrowing transactions with eager-loaded student & book."""
    sync_overdue_statuses()

    query = (
        BookIssue.query.join(Student, BookIssue.student_id == Student.id)
        .join(User, Student.user_id == User.id)
        .join(Book, BookIssue.book_id == Book.id)
        .options(
            joinedload(BookIssue.student).joinedload(Student.user),
            joinedload(BookIssue.book),
        )
    )

    cleaned_search = (search or "").strip()
    if cleaned_search:
        pattern = f"%{cleaned_search}%"
        query = query.filter(
            or_(
                BookIssue.transaction_code.ilike(pattern),
                Student.student_id.ilike(pattern),
                Student.roll_number.ilike(pattern),
                User.full_name.ilike(pattern),
                Book.title.ilike(pattern),
                Book.isbn.ilike(pattern),
            )
        )

    if overdue_only:
        query = query.filter(
            BookIssue.return_date.is_(None),
            BookIssue.due_date < date.today(),
        )
    elif status_filter:
        upper_status = status_filter.strip().upper()
        if upper_status == BookIssue.STATUS_RETURNED:
            query = query.filter(BookIssue.return_date.isnot(None))
        elif upper_status == BookIssue.STATUS_OVERDUE:
            query = query.filter(
                BookIssue.return_date.is_(None),
                BookIssue.due_date < date.today(),
            )
        elif upper_status == BookIssue.STATUS_ISSUED:
            query = query.filter(
                BookIssue.return_date.is_(None),
                BookIssue.due_date >= date.today(),
            )

    if student_id and student_id > 0:
        query = query.filter(BookIssue.student_id == student_id)

    if book_id and book_id > 0:
        query = query.filter(BookIssue.book_id == book_id)

    if date_from:
        query = query.filter(BookIssue.issue_date >= date_from)
    if date_to:
        query = query.filter(BookIssue.issue_date <= date_to)

    sort_key = (sort_by or "newest").strip().lower()
    if sort_key == "oldest":
        query = query.order_by(BookIssue.issue_date.asc(), BookIssue.id.asc())
    elif sort_key == "due_asc":
        query = query.order_by(BookIssue.due_date.asc(), BookIssue.id.desc())
    elif sort_key == "due_desc":
        query = query.order_by(BookIssue.due_date.desc(), BookIssue.id.desc())
    elif sort_key == "student_asc":
        query = query.order_by(User.full_name.asc(), BookIssue.id.desc())
    elif sort_key == "title_asc":
        query = query.order_by(Book.title.asc(), BookIssue.id.desc())
    else:
        query = query.order_by(BookIssue.issue_date.desc(), BookIssue.id.desc())

    safe_per_page = min(max(1, int(per_page or 12)), 50)
    return query.paginate(
        page=max(1, page),
        per_page=safe_per_page,
        error_out=False,
    )


def query_active_issues_for_return(search: str = ""):
    """Fetch currently active (unreturned) loans matching Student ID, Name, or ISBN."""
    sync_overdue_statuses()

    query = (
        BookIssue.query.join(Student, BookIssue.student_id == Student.id)
        .join(User, Student.user_id == User.id)
        .join(Book, BookIssue.book_id == Book.id)
        .options(
            joinedload(BookIssue.student).joinedload(Student.user),
            joinedload(BookIssue.book),
        )
        .filter(
            BookIssue.return_date.is_(None),
            BookIssue.status != BookIssue.STATUS_RETURNED,
        )
    )

    cleaned = (search or "").strip()
    if cleaned:
        pattern = f"%{cleaned}%"
        query = query.filter(
            or_(
                BookIssue.transaction_code.ilike(pattern),
                Student.student_id.ilike(pattern),
                Student.roll_number.ilike(pattern),
                User.full_name.ilike(pattern),
                Book.isbn.ilike(pattern),
                Book.title.ilike(pattern),
            )
        )

    return query.order_by(BookIssue.due_date.asc(), BookIssue.id.desc()).all()


def get_fine_management_overview(
    search: str = "",
    status_filter: str = "all",
    sort_by: str = "outstanding_desc",
    page: int = 1,
    per_page: int = 15,
) -> dict:
    """Return searchable, sortable, paginated fine-bearing transactions & totals."""
    from app.services.smart_search_service import SmartPagination

    sync_overdue_statuses()
    rules = LibraryRule.get_active_rules()
    today = date.today()
    cleaned_q = (search or "").strip().lower()
    cleaned_status = (status_filter or "all").strip().lower()
    sort_key = (sort_by or "outstanding_desc").strip().lower()
    safe_per_page = min(max(1, int(per_page or 15)), 50)

    candidates = (
        BookIssue.query.options(
            joinedload(BookIssue.student).joinedload(Student.user),
            joinedload(BookIssue.book),
        )
        .order_by(BookIssue.due_date.asc(), BookIssue.id.desc())
        .all()
    )

    fine_records = []
    total_outstanding = Decimal("0.00")
    total_assessed = Decimal("0.00")

    for tx in candidates:
        computed = tx.computed_fine(as_of=today, fine_rate=rules.fine_rate_decimal)
        paid = tx.paid_amount
        outstanding = max(Decimal("0.00"), computed - paid).quantize(Decimal("0.01"))
        if computed > Decimal("0.00") or paid > Decimal("0.00"):
            total_assessed += computed
            total_outstanding += outstanding

            stu_name = tx.student.user.full_name if tx.student and tx.student.user else ""
            stu_id_str = tx.student.display_student_id if tx.student else ""
            book_title = tx.book.title if tx.book else ""

            if cleaned_q:
                haystack = f"{tx.transaction_code} {stu_name} {stu_id_str} {book_title}".lower()
                if cleaned_q not in haystack:
                    continue

            if cleaned_status == "unpaid" and outstanding <= Decimal("0.00"):
                continue
            if cleaned_status == "settled" and outstanding > Decimal("0.00"):
                continue

            fine_records.append(
                {
                    "issue": tx,
                    "overdue_days": tx.overdue_days(as_of=today),
                    "computed_fine": computed,
                    "paid_amount": paid,
                    "outstanding_fine": outstanding,
                    "status": tx.effective_status(as_of=today),
                }
            )

    if sort_key == "due_asc":
        fine_records.sort(key=lambda r: (r["issue"].due_date, -r["issue"].id))
    elif sort_key == "fine_desc":
        fine_records.sort(key=lambda r: (-r["computed_fine"], r["issue"].due_date))
    elif sort_key == "fine_asc":
        fine_records.sort(key=lambda r: (r["computed_fine"], r["issue"].due_date))
    else:
        fine_records.sort(key=lambda r: (-r["outstanding_fine"], r["issue"].due_date))

    total_filtered = len(fine_records)
    import math as _math

    pages = max(1, _math.ceil(total_filtered / safe_per_page)) if total_filtered > 0 else 1
    curr_page = min(max(1, page), pages)
    sliced = fine_records[(curr_page - 1) * safe_per_page : curr_page * safe_per_page]
    pagination = SmartPagination(sliced, curr_page, safe_per_page, total_filtered)

    payments = (
        FinePayment.query.options(
            joinedload(FinePayment.issue).joinedload(BookIssue.book),
            joinedload(FinePayment.student).joinedload(Student.user),
            joinedload(FinePayment.recorded_by),
        )
        .order_by(FinePayment.paid_at.desc(), FinePayment.id.desc())
        .limit(50)
        .all()
    )

    total_collected = Decimal(
        str(db.session.query(func.coalesce(func.sum(FinePayment.amount_paid), 0)).scalar() or 0)
    ).quantize(Decimal("0.01"))

    return {
        "fine_per_day": rules.fine_rate_decimal,
        "total_assessed": total_assessed.quantize(Decimal("0.01")),
        "total_collected": total_collected,
        "total_outstanding": total_outstanding.quantize(Decimal("0.01")),
        "fine_records": sliced,
        "all_fine_records_count": total_filtered,
        "pagination": pagination,
        "payments": payments,
    }


def get_recent_borrowing_activity(limit: int = 8) -> list[dict]:
    """Return latest borrowing & return events for the Admin Dashboard."""
    sync_overdue_statuses()
    rows = (
        BookIssue.query.options(
            joinedload(BookIssue.student).joinedload(Student.user),
            joinedload(BookIssue.book),
        )
        .order_by(BookIssue.updated_at.desc(), BookIssue.id.desc())
        .limit(limit)
        .all()
    )
    items = []
    for tx in rows:
        stu_name = tx.student.user.full_name if tx.student and tx.student.user else "Unknown"
        stu_code = tx.student.display_student_id if tx.student else f"STU-{tx.student_id}"
        book_title = tx.book.title if tx.book else f"Book #{tx.book_id}"
        status = tx.effective_status()
        items.append(
            {
                "id": tx.id,
                "transaction_code": tx.transaction_code,
                "student_name": stu_name,
                "student_code": stu_code,
                "book_title": book_title,
                "issue_date": tx.issue_date.isoformat(),
                "due_date": tx.due_date.isoformat(),
                "return_date": tx.return_date.isoformat() if tx.return_date else None,
                "status": status,
                "fine": f"{tx.computed_fine():.2f}",
            }
        )
    return items
