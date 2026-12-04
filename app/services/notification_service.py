"""
Smart Notifications & Reading Reminders Service (Phase 9.5).

Provides:
- Persisted, deduplicated operational notifications (Book Issued, Returned, Due Today,
  Due Soon, Overdue Alert, Fine Updated, Fine Payment Receipt, Library Announcements)
- Optional personalized reading notifications (Recommendations, Reading Goal Reminders,
  New Books in preferred categories/interests) controlled by student preferences
- Student Notification Center state, read/unread counts, single/bulk mark-as-read,
  safe dismiss/clear (preserving dedup keys so auto-reminders never re-spam)
- Authorized Admin/Librarian general announcements scoped without exposing student PII
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import re
from typing import Any, Optional

from sqlalchemy.orm import joinedload

from app import db
from app.models.activity_log import ActivityLog
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.fine_payment import FinePayment
from app.models.library_rule import LibraryRule
from app.models.notification import (
    LibraryAnnouncement,
    NotificationPreference,
    StudentNotification,
)
from app.models.reading_goal import ReadingGoal
from app.models.student import Student
from app.models.user import User
from app.services.audit_service import record_activity


TOKEN_RE = re.compile(r"[a-z0-9]{3,}")


def _target_section_for_type(notification_type: str) -> str:
    if notification_type in (
        StudentNotification.TYPE_FINE_UPDATED,
        StudentNotification.TYPE_FINE_PAID,
    ):
        return "fines"
    if notification_type in (
        StudentNotification.TYPE_RECOMMENDATION,
        StudentNotification.TYPE_NEW_BOOK,
    ):
        return "books"
    if notification_type == StudentNotification.TYPE_GOAL_REMINDER:
        return "dashboard"
    return "history"


def create_notification_once(
    student_id: int,
    notification_type: str,
    title: str,
    message: str,
    dedup_key: Optional[str] = None,
    category: Optional[str] = None,
    related_record_type: Optional[str] = None,
    related_record_id: Optional[int] = None,
    target_section: Optional[str] = None,
    target_url: Optional[str] = None,
    existing_keys: Optional[set[str]] = None,
    commit: bool = False,
) -> Optional[StudentNotification]:
    """
    Create a StudentNotification unless `dedup_key` already exists for `student_id`.
    """
    if dedup_key:
        if existing_keys is not None:
            if dedup_key in existing_keys:
                return None
        else:
            found = (
                db.session.query(StudentNotification.id)
                .filter_by(student_id=student_id, dedup_key=dedup_key)
                .first()
            )
            if found:
                return None

    default_cat = StudentNotification.BADGE_META.get(
        notification_type, ("Alert", "bell", "info")
    )[2]
    notif = StudentNotification(
        student_id=student_id,
        notification_type=notification_type,
        category=category or default_cat,
        title=title[:180],
        message=message,
        dedup_key=dedup_key[:120] if dedup_key else None,
        related_record_type=related_record_type,
        related_record_id=related_record_id,
        target_section=target_section or _target_section_for_type(notification_type),
        target_url=target_url,
    )
    db.session.add(notif)
    if existing_keys is not None and dedup_key:
        existing_keys.add(dedup_key)
    if commit:
        db.session.commit()
    return notif


# ── Real Backend Event Hooks (Circulation & Books) ────────────────────────


def notify_book_issued(issue: BookIssue, commit: bool = False) -> Optional[StudentNotification]:
    """Create immediate confirmation notification when a book is issued."""
    book_title = issue.book.title if issue.book else f"Book #{issue.book_id}"
    return create_notification_once(
        student_id=issue.student_id,
        notification_type=StudentNotification.TYPE_BOOK_ISSUED,
        title=f"Book Issued: '{book_title}' ({issue.transaction_code})",
        message=(
            f"Issued on {issue.issue_date.isoformat()}. "
            f"Please return this copy by {issue.due_date.isoformat()}."
        ),
        dedup_key=f"ISSUED:{issue.id}",
        related_record_type="BookIssue",
        related_record_id=issue.id,
        target_section="history",
        commit=commit,
    )


def notify_book_returned(
    issue: BookIssue,
    fine_amount: Decimal,
    overdue_days: int,
    commit: bool = False,
) -> Optional[StudentNotification]:
    """Create confirmation notification on book return and fine alert if assessed."""
    book_title = issue.book.title if issue.book else f"Book #{issue.book_id}"
    ret_date_str = issue.return_date.isoformat() if issue.return_date else date.today().isoformat()
    fine_val = Decimal(str(fine_amount or 0)).quantize(Decimal("0.01"))

    fine_note = (
        f" Late return fine assessed: {fine_val:.2f} ({overdue_days} overdue day(s))."
        if fine_val > Decimal("0.00")
        else " Returned with no overdue fine."
    )
    notif = create_notification_once(
        student_id=issue.student_id,
        notification_type=StudentNotification.TYPE_BOOK_RETURNED,
        title=f"Book Returned: '{book_title}' ({issue.transaction_code})",
        message=f"Successfully returned on {ret_date_str}.{fine_note}",
        dedup_key=f"RETURNED:{issue.id}",
        related_record_type="BookIssue",
        related_record_id=issue.id,
        target_section="history",
        commit=False,
    )

    if fine_val > Decimal("0.00"):
        unpaid = issue.outstanding_fine()
        status_txt = "Paid in full" if unpaid <= Decimal("0.00") else f"Unpaid balance: {unpaid:.2f}"
        create_notification_once(
            student_id=issue.student_id,
            notification_type=StudentNotification.TYPE_FINE_UPDATED,
            title=f"Overdue Fine Assessed: {fine_val:.2f} ({issue.transaction_code})",
            message=(
                f"A fine of {fine_val:.2f} was assessed on returned book '{book_title}' "
                f"({overdue_days} day(s) overdue). Status: {status_txt}."
            ),
            dedup_key=f"FINE:{issue.id}:{fine_val:.2f}",
            related_record_type="BookIssue",
            related_record_id=issue.id,
            target_section="fines",
            commit=False,
        )

    if commit:
        db.session.commit()
    return notif


def notify_fine_payment_recorded(
    issue: BookIssue,
    payment: FinePayment,
    remaining_unpaid: Decimal,
    commit: bool = False,
) -> Optional[StudentNotification]:
    """Notify student accurately when staff records a verified fine payment."""
    book_title = issue.book.title if issue.book else f"Book #{issue.book_id}"
    rem = Decimal(str(remaining_unpaid or 0)).quantize(Decimal("0.01"))
    status_note = "Fine settled in full." if rem <= Decimal("0.00") else f"Remaining unpaid balance: {rem:.2f}."
    return create_notification_once(
        student_id=issue.student_id,
        notification_type=StudentNotification.TYPE_FINE_PAID,
        title=f"Fine Payment Recorded: {payment.amount_decimal:.2f} ({payment.receipt_number})",
        message=(
            f"Payment of {payment.amount_decimal:.2f} via {payment.payment_method} for "
            f"'{book_title}' ({issue.transaction_code}). {status_note}"
        ),
        dedup_key=f"PAYMENT:{payment.id}",
        related_record_type="FinePayment",
        related_record_id=payment.id,
        target_section="fines",
        commit=commit,
    )


def notify_issue_overdue_and_fine(
    issue: BookIssue,
    as_of: Optional[date] = None,
    fine_rate: Optional[Decimal] = None,
    existing_keys: Optional[set[str]] = None,
    commit: bool = False,
) -> None:
    """Create non-duplicated overdue alert and live fine-update notice for an active overdue loan."""
    today = as_of or date.today()
    book_title = issue.book.title if issue.book else f"Book #{issue.book_id}"
    days_late = issue.overdue_days(as_of=today)
    fine_due = issue.computed_fine(as_of=today, fine_rate=fine_rate)
    unpaid = issue.outstanding_fine(as_of=today, fine_rate=fine_rate)

    create_notification_once(
        student_id=issue.student_id,
        notification_type=StudentNotification.TYPE_OVERDUE,
        title=f"Overdue: '{book_title}' ({issue.transaction_code})",
        message=(
            f"This book was due on {issue.due_date.isoformat()} and is {days_late} day(s) overdue. "
            f"Accrued fine: {fine_due:.2f}. Please return it to the library desk."
        ),
        dedup_key=f"OVERDUE:{issue.id}",
        related_record_type="BookIssue",
        related_record_id=issue.id,
        target_section="history",
        existing_keys=existing_keys,
        commit=False,
    )

    if unpaid > Decimal("0.00"):
        paid_val = issue.paid_amount
        pay_status = "Partially Paid" if paid_val > Decimal("0.00") else "Unpaid"
        create_notification_once(
            student_id=issue.student_id,
            notification_type=StudentNotification.TYPE_FINE_UPDATED,
            title=f"Fine Updated: {fine_due:.2f} ({issue.transaction_code})",
            message=(
                f"Overdue fine for '{book_title}' is {fine_due:.2f} "
                f"(Unpaid: {unpaid:.2f}, Status: {pay_status})."
            ),
            dedup_key=f"FINE:{issue.id}:{fine_due:.2f}",
            related_record_type="BookIssue",
            related_record_id=issue.id,
            target_section="fines",
            existing_keys=existing_keys,
            commit=False,
        )

    if commit:
        db.session.commit()


def notify_students_about_new_book(book: Book, commit: bool = True) -> int:
    """
    Notify active students whose preferred categories or reading interests match `book`
    (strictly respecting `NotificationPreference.enable_new_books`).
    """
    cat_name = book.category.name if book.category else ""
    book_tokens = set(TOKEN_RE.findall(f"{cat_name} {book.title} {book.description or ''}".lower()))

    active_students = (
        Student.query.join(User, Student.user_id == User.id)
        .options(joinedload(Student.notification_preference))
        .filter(User.is_active.is_(True), User.role == User.ROLE_STUDENT)
        .all()
    )
    if not active_students:
        return 0

    # Batch fetch category IDs borrowed by active students
    borrowed_cat_rows = (
        db.session.query(BookIssue.student_id, Book.category_id)
        .join(Book, BookIssue.book_id == Book.id)
        .all()
    )
    student_cats: dict[int, set[int]] = {}
    for sid, cid in borrowed_cat_rows:
        if cid:
            student_cats.setdefault(sid, set()).add(cid)

    created = 0
    for stu in active_students:
        pref = stu.notification_preference
        if pref is not None and not pref.enable_new_books:
            continue

        matches_cat = bool(book.category_id and book.category_id in student_cats.get(stu.id, set()))
        interest_tokens = set(TOKEN_RE.findall(f"{stu.reading_interests or ''} {stu.department or ''}".lower()))
        matches_interest = bool(book_tokens & interest_tokens)

        if not (matches_cat or matches_interest):
            continue

        reason = (
            f"Added in your preferred category '{cat_name}'."
            if matches_cat and cat_name
            else f"Matches your reading interests ({cat_name or 'Catalog'})."
        )
        res = create_notification_once(
            student_id=stu.id,
            notification_type=StudentNotification.TYPE_NEW_BOOK,
            title=f"New Book Available: '{book.title}'",
            message=f"By {book.author}. {reason}",
            dedup_key=f"NEW_BOOK:{book.id}",
            related_record_type="Book",
            related_record_id=book.id,
            target_section="books",
            commit=False,
        )
        if res is not None:
            created += 1

    if created and commit:
        db.session.commit()
    return created


# ── Student Sync (Due Reminders + Optional Personalized Intelligence) ─────


def sync_student_notifications(student: Student, as_of: Optional[date] = None) -> int:
    """
    Synchronize persisted due-date, overdue, fine, and preference-governed reading
    notifications for `student` cleanly without creating duplicate alerts.
    """
    from app.services.circulation_service import sync_overdue_statuses

    today = as_of or date.today()
    sync_overdue_statuses(as_of=today)

    rules = LibraryRule.get_active_rules()
    soon_cutoff = today + timedelta(days=3)
    month_key = today.strftime("%Y-%m")

    existing_keys = {
        row[0]
        for row in db.session.query(StudentNotification.dedup_key)
        .filter(
            StudentNotification.student_id == student.id,
            StudentNotification.dedup_key.isnot(None),
        )
        .all()
    }

    created_count = 0

    def _track(notif: Optional[StudentNotification]) -> None:
        nonlocal created_count
        if notif is not None:
            created_count += 1

    issues = (
        BookIssue.query.options(joinedload(BookIssue.book).joinedload(Book.category))
        .filter(BookIssue.student_id == student.id)
        .order_by(BookIssue.issue_date.desc(), BookIssue.id.desc())
        .all()
    )

    borrowed_cat_ids: set[int] = set()
    completed_this_month = 0

    for tx in issues:
        book_title = tx.book.title if tx.book else f"Book #{tx.book_id}"
        if tx.book and tx.book.category_id:
            borrowed_cat_ids.add(tx.book.category_id)

        eff_status = tx.effective_status(as_of=today)
        fine_due = tx.computed_fine(as_of=today, fine_rate=rules.fine_rate_decimal)
        unpaid = tx.outstanding_fine(as_of=today, fine_rate=rules.fine_rate_decimal)

        if eff_status == BookIssue.STATUS_OVERDUE:
            days_late = tx.overdue_days(as_of=today)
            _track(
                create_notification_once(
                    student_id=student.id,
                    notification_type=StudentNotification.TYPE_OVERDUE,
                    title=f"Overdue: '{book_title}' ({tx.transaction_code})",
                    message=(
                        f"This book was due on {tx.due_date.isoformat()} and is {days_late} day(s) overdue. "
                        f"Accrued fine: {fine_due:.2f}. Please return it to the library desk."
                    ),
                    dedup_key=f"OVERDUE:{tx.id}",
                    related_record_type="BookIssue",
                    related_record_id=tx.id,
                    target_section="history",
                    existing_keys=existing_keys,
                )
            )
        elif not tx.is_returned and tx.due_date == today:
            _track(
                create_notification_once(
                    student_id=student.id,
                    notification_type=StudentNotification.TYPE_DUE_TODAY,
                    title=f"Due Today: '{book_title}' ({tx.transaction_code})",
                    message=f"Your borrowed copy is due today ({tx.due_date.isoformat()}). Please return it on time.",
                    dedup_key=f"DUE_TODAY:{tx.id}:{tx.due_date.isoformat()}",
                    related_record_type="BookIssue",
                    related_record_id=tx.id,
                    target_section="history",
                    existing_keys=existing_keys,
                )
            )
        elif not tx.is_returned and today < tx.due_date <= soon_cutoff:
            days_left = (tx.due_date - today).days
            _track(
                create_notification_once(
                    student_id=student.id,
                    notification_type=StudentNotification.TYPE_DUE_SOON,
                    title=f"Upcoming Due Date: '{book_title}' ({tx.transaction_code})",
                    message=f"Your borrowed copy is due in {days_left} day(s) ({tx.due_date.isoformat()}).",
                    dedup_key=f"DUE_SOON:{tx.id}:{tx.due_date.isoformat()}",
                    related_record_type="BookIssue",
                    related_record_id=tx.id,
                    target_section="history",
                    existing_keys=existing_keys,
                )
            )

        if unpaid > Decimal("0.00"):
            paid_val = tx.paid_amount
            pay_status = "Partially Paid" if paid_val > Decimal("0.00") else "Unpaid"
            _track(
                create_notification_once(
                    student_id=student.id,
                    notification_type=StudentNotification.TYPE_FINE_UPDATED,
                    title=f"Outstanding Fine: {unpaid:.2f} ({tx.transaction_code})",
                    message=(
                        f"Fine of {fine_due:.2f} applies to '{book_title}' "
                        f"(Unpaid: {unpaid:.2f}, Status: {pay_status})."
                    ),
                    dedup_key=f"FINE:{tx.id}:{fine_due:.2f}",
                    related_record_type="BookIssue",
                    related_record_id=tx.id,
                    target_section="fines",
                    existing_keys=existing_keys,
                )
            )

        if tx.is_returned and tx.return_date:
            if tx.return_date.strftime("%Y-%m") == month_key:
                completed_this_month += 1
            _track(
                create_notification_once(
                    student_id=student.id,
                    notification_type=StudentNotification.TYPE_BOOK_RETURNED,
                    title=f"Book Returned: '{book_title}' ({tx.transaction_code})",
                    message=f"Successfully returned on {tx.return_date.isoformat()}.",
                    dedup_key=f"RETURNED:{tx.id}",
                    related_record_type="BookIssue",
                    related_record_id=tx.id,
                    target_section="history",
                    existing_keys=existing_keys,
                )
            )
        else:
            _track(
                create_notification_once(
                    student_id=student.id,
                    notification_type=StudentNotification.TYPE_BOOK_ISSUED,
                    title=f"Book Issued: '{book_title}' ({tx.transaction_code})",
                    message=f"Issued on {tx.issue_date.isoformat()}. Please return by {tx.due_date.isoformat()}.",
                    dedup_key=f"ISSUED:{tx.id}",
                    related_record_type="BookIssue",
                    related_record_id=tx.id,
                    target_section="history",
                    existing_keys=existing_keys,
                )
            )

    # Sync any recorded fine payments not yet persisted as notifications
    payments = (
        FinePayment.query.options(joinedload(FinePayment.issue).joinedload(BookIssue.book))
        .filter(FinePayment.student_id == student.id)
        .order_by(FinePayment.paid_at.desc())
        .limit(15)
        .all()
    )
    for pay in payments:
        tx_code = pay.issue.transaction_code if pay.issue else f"#{pay.book_issue_id}"
        _track(
            create_notification_once(
                student_id=student.id,
                notification_type=StudentNotification.TYPE_FINE_PAID,
                title=f"Fine Payment Recorded: {pay.amount_decimal:.2f} ({pay.receipt_number})",
                message=f"Paid via {pay.payment_method} for transaction {tx_code}.",
                dedup_key=f"PAYMENT:{pay.id}",
                related_record_type="FinePayment",
                related_record_id=pay.id,
                target_section="fines",
                existing_keys=existing_keys,
            )
        )

    # ── Optional Personalized Reading Notifications (Preference-Controlled) ──
    prefs = NotificationPreference.get_or_create_for_student(student.id)

    if prefs.enable_recommendations and f"REC:{month_key}" not in existing_keys:
        from app.services.recommendation_service import get_recommendations_for_student

        rec_data = get_recommendations_for_student(student, limit=2)
        picks = rec_data.get("recommendations", [])
        if picks:
            titles_str = " and ".join(f"'{p['title']}'" for p in picks[:2])
            _track(
                create_notification_once(
                    student_id=student.id,
                    notification_type=StudentNotification.TYPE_RECOMMENDATION,
                    title=f"Reading Picks for You ({today.strftime('%b %Y')})",
                    message=f"Suggested available titles based on your profile: {titles_str}.",
                    dedup_key=f"REC:{month_key}",
                    target_section="books",
                    existing_keys=existing_keys,
                )
            )

    if prefs.enable_goal_reminders:
        goal = ReadingGoal.query.filter_by(student_id=student.id, goal_month=month_key).first()
        if goal and goal.target_books > 0:
            if completed_this_month >= goal.target_books:
                _track(
                    create_notification_once(
                        student_id=student.id,
                        notification_type=StudentNotification.TYPE_GOAL_REMINDER,
                        title=f"Monthly Reading Goal Reached ({today.strftime('%B %Y')})!",
                        message=(
                            f"You completed {completed_this_month} of {goal.target_books} planned book(s) this month."
                        ),
                        dedup_key=f"GOAL_DONE:{month_key}:{goal.target_books}",
                        target_section="dashboard",
                        existing_keys=existing_keys,
                    )
                )
            else:
                remaining = goal.target_books - completed_this_month
                pct = int(round((completed_this_month / float(goal.target_books)) * 100))
                _track(
                    create_notification_once(
                        student_id=student.id,
                        notification_type=StudentNotification.TYPE_GOAL_REMINDER,
                        title=f"Reading Goal Progress: {pct}% ({completed_this_month}/{goal.target_books})",
                        message=(
                            f"You have completed {completed_this_month} book(s) in {today.strftime('%B %Y')}. "
                            f"Return {remaining} more book(s) to reach your goal."
                        ),
                        dedup_key=f"GOAL_PROG:{month_key}:{completed_this_month}:{goal.target_books}",
                        target_section="dashboard",
                        existing_keys=existing_keys,
                    )
                )
        elif len(issues) > 0 and f"SUMMARY:{month_key}" not in existing_keys:
            returned_total = sum(1 for tx in issues if tx.is_returned)
            _track(
                create_notification_once(
                    student_id=student.id,
                    notification_type=StudentNotification.TYPE_GOAL_REMINDER,
                    title=f"Monthly Reading Summary ({today.strftime('%B %Y')})",
                    message=(
                        f"You have borrowed {len(issues)} book(s) overall with {returned_total} completed return(s). "
                        "Visit My Reading Insights to set a monthly reading goal."
                    ),
                    dedup_key=f"SUMMARY:{month_key}",
                    target_section="dashboard",
                    existing_keys=existing_keys,
                )
            )

    if prefs.enable_new_books:
        interest_tokens = set(TOKEN_RE.findall(f"{student.reading_interests or ''} {student.department or ''}".lower()))
        if borrowed_cat_ids or interest_tokens:
            cutoff_dt = datetime.now(timezone.utc) - timedelta(days=14)
            recent_books = (
                Book.query.options(joinedload(Book.category))
                .filter(Book.available_copies > 0, Book.created_at >= cutoff_dt)
                .order_by(Book.created_at.desc())
                .limit(12)
                .all()
            )
            matched_new = 0
            for b in recent_books:
                if f"NEW_BOOK:{b.id}" in existing_keys:
                    continue
                cat_name = b.category.name if b.category else ""
                b_tokens = set(TOKEN_RE.findall(f"{cat_name} {b.title} {b.description or ''}".lower()))
                if (b.category_id and b.category_id in borrowed_cat_ids) or bool(b_tokens & interest_tokens):
                    _track(
                        create_notification_once(
                            student_id=student.id,
                            notification_type=StudentNotification.TYPE_NEW_BOOK,
                            title=f"New Book in Catalog: '{b.title}'",
                            message=f"By {b.author} ({cat_name or 'Library Catalog'}) is now available.",
                            dedup_key=f"NEW_BOOK:{b.id}",
                            related_record_type="Book",
                            related_record_id=b.id,
                            target_section="books",
                            existing_keys=existing_keys,
                        )
                    )
                    matched_new += 1
                    if matched_new >= 2:
                        break

    if created_count > 0:
        db.session.commit()

    return created_count


# ── Notification Center Query & User Actions ───────────────────────────────


def get_student_notification_center(
    student: Student,
    filter_tab: str = "all",
    search: str = "",
    notif_type: str = "all",
    sort_by: str = "unread_first",
    page: int = 1,
    per_page: int = 15,
    as_of: Optional[date] = None,
) -> dict[str, Any]:
    """Return synchronized, searchable, filterable, sortable, and paginated notifications."""
    import math as _math
    from app.services.smart_search_service import SmartPagination

    sync_student_notifications(student, as_of=as_of)
    prefs = NotificationPreference.get_or_create_for_student(student.id)

    sort_key = (sort_by or "unread_first").strip().lower()
    order_cols = (
        (StudentNotification.created_at.asc(), StudentNotification.id.asc())
        if sort_key == "oldest"
        else (
            (StudentNotification.created_at.desc(), StudentNotification.id.desc())
            if sort_key == "newest"
            else (
                StudentNotification.is_read.asc(),
                StudentNotification.created_at.desc(),
                StudentNotification.id.desc(),
            )
        )
    )

    all_rows = (
        StudentNotification.query.filter(
            StudentNotification.student_id == student.id,
            StudentNotification.is_dismissed.is_(False),
        )
        .order_by(*order_cols)
        .all()
    )

    unread_count = sum(1 for n in all_rows if not n.is_read)
    read_count = sum(1 for n in all_rows if n.is_read)
    urgent_count = sum(1 for n in all_rows if (not n.is_read and n.is_urgent))

    cleaned_tab = (filter_tab or "all").strip().lower()
    if cleaned_tab == "unread":
        filtered_rows = [n for n in all_rows if not n.is_read]
    elif cleaned_tab == "read":
        filtered_rows = [n for n in all_rows if n.is_read]
    else:
        cleaned_tab = "all"
        filtered_rows = all_rows

    cleaned_type = (notif_type or "all").strip().lower()
    type_groups = {
        "borrowing": {
            StudentNotification.TYPE_BOOK_ISSUED,
            StudentNotification.TYPE_BOOK_RETURNED,
            StudentNotification.TYPE_RECORD_UPDATED,
        },
        "due_overdue": {
            StudentNotification.TYPE_DUE_SOON,
            StudentNotification.TYPE_DUE_TODAY,
            StudentNotification.TYPE_OVERDUE,
        },
        "fines": {
            StudentNotification.TYPE_FINE_UPDATED,
            StudentNotification.TYPE_FINE_PAID,
        },
        "announcements": {StudentNotification.TYPE_ANNOUNCEMENT},
        "reading": {
            StudentNotification.TYPE_RECOMMENDATION,
            StudentNotification.TYPE_GOAL_REMINDER,
            StudentNotification.TYPE_NEW_BOOK,
        },
    }
    if cleaned_type in type_groups:
        allowed_set = type_groups[cleaned_type]
        filtered_rows = [n for n in filtered_rows if n.notification_type in allowed_set]

    cleaned_q = (search or "").strip().lower()
    if cleaned_q:
        filtered_rows = [
            n
            for n in filtered_rows
            if cleaned_q in (n.title or "").lower() or cleaned_q in (n.message or "").lower()
        ]

    safe_per_page = min(max(1, int(per_page or 15)), 50)
    total_filtered = len(filtered_rows)
    pages = max(1, _math.ceil(total_filtered / safe_per_page)) if total_filtered > 0 else 1
    curr_page = min(max(1, page), pages)
    paged_rows = filtered_rows[(curr_page - 1) * safe_per_page : curr_page * safe_per_page]
    pagination = SmartPagination(paged_rows, curr_page, safe_per_page, total_filtered)

    items = [
        {
            "id": n.id,
            "notification_type": n.notification_type,
            "category": n.category,
            "badge": n.badge,
            "icon": n.icon,
            "title": n.title,
            "message": n.message,
            "is_read": n.is_read,
            "is_urgent": n.is_urgent,
            "is_mandatory": n.notification_type in StudentNotification.MANDATORY_TYPES,
            "created_at": n.created_at.strftime("%Y-%m-%d %H:%M UTC") if n.created_at else "",
            "date_label": n.created_at.strftime("%b %d, %Y %H:%M") if n.created_at else "",
            "target_section": n.target_section,
        }
        for n in paged_rows
    ]

    return {
        "items": items,
        "all_rows": all_rows,
        "filter_tab": cleaned_tab,
        "notif_type": cleaned_type,
        "search": search or "",
        "sort_by": sort_key,
        "pagination": pagination,
        "filtered_count": total_filtered,
        "total_count": len(all_rows),
        "unread_count": unread_count,
        "read_count": read_count,
        "urgent_count": urgent_count,
        "preferences": {
            "enable_recommendations": prefs.enable_recommendations,
            "enable_goal_reminders": prefs.enable_goal_reminders,
            "enable_new_books": prefs.enable_new_books,
        },
    }


def mark_notification_as_read(student_id: int, notif_id: int) -> Optional[StudentNotification]:
    """Mark one notification belonging strictly to `student_id` as read."""
    notif = StudentNotification.query.filter_by(
        id=notif_id,
        student_id=student_id,
        is_dismissed=False,
    ).first()
    if not notif:
        return None
    notif.mark_read()
    db.session.commit()
    return notif


def mark_all_notifications_as_read(student_id: int) -> int:
    """Mark every unread, non-dismissed notification for `student_id` as read."""
    rows = StudentNotification.query.filter_by(
        student_id=student_id,
        is_read=False,
        is_dismissed=False,
    ).all()
    for n in rows:
        n.mark_read()
    if rows:
        db.session.commit()
    return len(rows)


def dismiss_notification(student_id: int, notif_id: int) -> bool:
    """Soft-clear a notification for `student_id` while retaining dedup_key."""
    notif = StudentNotification.query.filter_by(
        id=notif_id,
        student_id=student_id,
        is_dismissed=False,
    ).first()
    if not notif:
        return False
    notif.is_dismissed = True
    notif.mark_read()
    db.session.commit()
    return True


def clear_read_notifications(student_id: int) -> int:
    """Clear all already-read notifications for `student_id`."""
    rows = StudentNotification.query.filter_by(
        student_id=student_id,
        is_read=True,
        is_dismissed=False,
    ).all()
    for n in rows:
        n.is_dismissed = True
    if rows:
        db.session.commit()
    return len(rows)


def update_notification_preferences(
    student: Student,
    enable_recommendations: bool,
    enable_goal_reminders: bool,
    enable_new_books: bool,
) -> NotificationPreference:
    """Persist student opt-in preferences for optional reading notifications."""
    prefs = NotificationPreference.get_or_create_for_student(student.id)
    prefs.enable_recommendations = bool(enable_recommendations)
    prefs.enable_goal_reminders = bool(enable_goal_reminders)
    prefs.enable_new_books = bool(enable_new_books)
    db.session.commit()
    return prefs


# ── Staff Announcements (Admin & Librarian) ────────────────────────────────


def get_announcement_audience_choices() -> list[tuple[str, str]]:
    """Build non-PII audience choices from registered departments."""
    choices = [(LibraryAnnouncement.AUDIENCE_ALL, "All Active Students")]
    depts = (
        db.session.query(Student.department)
        .filter(Student.department.isnot(None))
        .distinct()
        .order_by(Student.department.asc())
        .all()
    )
    for (dept,) in depts:
        cleaned = (dept or "").strip()
        if cleaned:
            choices.append((f"DEPT:{cleaned}", f"Department: {cleaned}"))
    return choices


def publish_library_announcement(
    sender: User,
    title: str,
    message: str,
    target_audience: str = LibraryAnnouncement.AUDIENCE_ALL,
) -> LibraryAnnouncement:
    """
    Validate and broadcast an official library announcement from an Admin or Librarian
    to active students in the chosen audience without exposing private student records.
    """
    if not sender or sender.role not in (User.ROLE_ADMIN, User.ROLE_LIBRARIAN):
        raise PermissionError("Only Administrators or Librarians may publish announcements.")

    cleaned_title = " ".join((title or "").strip().split())
    cleaned_message = (message or "").strip()
    cleaned_audience = (target_audience or LibraryAnnouncement.AUDIENCE_ALL).strip()

    if len(cleaned_title) < 3 or len(cleaned_title) > 160:
        raise ValueError("Announcement title must be between 3 and 160 characters.")
    if len(cleaned_message) < 5 or len(cleaned_message) > 2000:
        raise ValueError("Announcement message must be between 5 and 2000 characters.")

    student_query = (
        Student.query.join(User, Student.user_id == User.id)
        .filter(User.is_active.is_(True), User.role == User.ROLE_STUDENT)
    )
    if cleaned_audience != LibraryAnnouncement.AUDIENCE_ALL:
        if not cleaned_audience.startswith("DEPT:") or len(cleaned_audience) <= 5:
            raise ValueError("Invalid target audience selected.")
        dept_name = cleaned_audience[5:]
        student_query = student_query.filter(Student.department == dept_name)

    recipients = student_query.all()

    announcement = LibraryAnnouncement(
        title=cleaned_title,
        message=cleaned_message,
        target_audience=cleaned_audience,
        sender_user_id=sender.id,
        sender_name=sender.full_name,
        sender_role=sender.role,
        recipients_count=len(recipients),
    )
    db.session.add(announcement)
    db.session.flush()

    full_body = f"{cleaned_message}\n\n— Sent by {sender.full_name} ({sender.role.title()})"
    for stu in recipients:
        create_notification_once(
            student_id=stu.id,
            notification_type=StudentNotification.TYPE_ANNOUNCEMENT,
            title=cleaned_title,
            message=full_body,
            dedup_key=f"ANNOUNCE:{announcement.id}",
            related_record_type="LibraryAnnouncement",
            related_record_id=announcement.id,
            target_section="dashboard",
            commit=False,
        )

    record_activity(
        action="ANNOUNCEMENT_PUBLISHED",
        description=(
            f"Published announcement '{announcement.title}' to {announcement.audience_label} "
            f"({len(recipients)} recipient(s))."
        ),
        user=sender,
        status=ActivityLog.STATUS_SUCCESS,
        related_record_type="LibraryAnnouncement",
        related_record_id=announcement.id,
        commit=False,
    )

    db.session.commit()
    return announcement
