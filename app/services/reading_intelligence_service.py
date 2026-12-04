"""
Personalized Reading Intelligence Service (Phase 9.3).

Computes verified, student-isolated reading analytics, monthly reading goals,
milestones, and chronological activity timelines strictly from SQLAlchemy records
scoped to `student.id`. Never exposes another student's borrowing data or
generates synthetic records.
"""

from collections import Counter
from datetime import date, timedelta
from typing import Any, Optional

from sqlalchemy.orm import joinedload

from app import db
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.reading_goal import ReadingGoal
from app.models.student import Student


MIN_GOAL_BOOKS = 1
MAX_GOAL_BOOKS = 50


def _recent_month_window(ref_date: date, months: int = 6) -> list[tuple[str, str]]:
    """Return ordered `(YYYY-MM, 'Mon YYYY')` tuples ending with `ref_date`'s month."""
    total_months = ref_date.year * 12 + (ref_date.month - 1)
    result: list[tuple[str, str]] = []
    for offset in range(months - 1, -1, -1):
        idx = total_months - offset
        yr = idx // 12
        mo = (idx % 12) + 1
        d = date(yr, mo, 1)
        result.append((d.strftime("%Y-%m"), d.strftime("%b %Y")))
    return result


def _build_milestones(
    total_returned: int,
    completed_this_month: int,
    target_books: Optional[int],
) -> list[dict[str, Any]]:
    """Derive completed and upcoming borrowing milestones strictly from real return counts."""
    specs = [
        ("First Book Completed", 1, total_returned, "Returned your 1st library book"),
        ("Dedicated Reader (3 Books)", 3, total_returned, "Completed 3 returned books"),
        ("Avid Scholar (5 Books)", 5, total_returned, "Completed 5 returned books"),
        ("Library Champion (10 Books)", 10, total_returned, "Completed 10 returned books"),
    ]
    milestones: list[dict[str, Any]] = []
    for title, threshold, actual, desc in specs:
        milestones.append(
            {
                "title": title,
                "description": desc,
                "achieved": actual >= threshold,
                "progress": min(actual, threshold),
                "target": threshold,
            }
        )

    if target_books and target_books > 0:
        milestones.insert(
            0,
            {
                "title": f"Monthly Goal ({target_books} Books)",
                "description": f"Complete {target_books} returned book(s) this month",
                "achieved": completed_this_month >= target_books,
                "progress": min(completed_this_month, target_books),
                "target": target_books,
            },
        )
    return milestones


def get_student_reading_insights(
    student: Student,
    as_of: Optional[date] = None,
) -> dict[str, Any]:
    """
    Build the complete "My Reading Insights" payload strictly scoped to `student.id`.

    Goal Calculation Rule (consistent across UI & API):
    - Only books with `is_returned == True` and `return_date` in the current calendar
      month (`YYYY-MM`) count toward completed monthly reading progress.
    - Active `ISSUED` or `OVERDUE` books are tracked separately as in-progress loans
      and are NEVER counted as completed/returned.
    """
    today = as_of or date.today()
    month_key = today.strftime("%Y-%m")
    month_label = today.strftime("%B %Y")

    issues = (
        BookIssue.query.options(joinedload(BookIssue.book).joinedload(Book.category))
        .filter(BookIssue.student_id == student.id)
        .order_by(BookIssue.issue_date.desc(), BookIssue.id.desc())
        .all()
    )

    total_borrowed = len(issues)
    currently_borrowed = 0
    total_returned = 0
    overdue_count = 0

    category_counts: Counter[str] = Counter()
    author_counts: Counter[str] = Counter()

    month_window = _recent_month_window(today, months=6)
    window_keys = [k for k, _ in month_window]
    window_labels = [lbl for _, lbl in month_window]
    monthly_borrowed_map: Counter[str] = Counter()
    monthly_returned_map: Counter[str] = Counter()

    completed_this_month = 0
    in_progress_this_month = 0
    recent_borrows: list[dict[str, Any]] = []
    timeline_events: list[tuple[date, int, int, dict[str, Any]]] = []
    recent_cutoff = today - timedelta(days=30)
    recent_activity_count = 0

    for tx in issues:
        eff_status = tx.effective_status(as_of=today)
        book = tx.book
        title = book.title if book else f"Book #{tx.book_id}"
        author = book.author if book else "Unknown Author"
        category_name = book.category.name if book and book.category else "General"

        category_counts[category_name] += 1
        if author:
            author_counts[author] += 1

        issue_month = tx.issue_date.strftime("%Y-%m") if tx.issue_date else ""
        if issue_month:
            monthly_borrowed_map[issue_month] += 1

        if tx.issue_date and tx.issue_date >= recent_cutoff:
            recent_activity_count += 1

        if eff_status == BookIssue.STATUS_RETURNED:
            total_returned += 1
            ret_month = tx.return_date.strftime("%Y-%m") if tx.return_date else ""
            if ret_month:
                monthly_returned_map[ret_month] += 1
            if ret_month == month_key:
                completed_this_month += 1
            if tx.return_date and tx.return_date >= recent_cutoff:
                recent_activity_count += 1
        else:
            currently_borrowed += 1
            if eff_status == BookIssue.STATUS_OVERDUE:
                overdue_count += 1
            if issue_month == month_key:
                in_progress_this_month += 1

        if len(recent_borrows) < 5:
            recent_borrows.append(
                {
                    "id": tx.id,
                    "transaction_code": tx.transaction_code,
                    "book_id": tx.book_id,
                    "title": title,
                    "author": author,
                    "category": category_name,
                    "issue_date": tx.issue_date.isoformat(),
                    "due_date": tx.due_date.isoformat(),
                    "return_date": tx.return_date.isoformat() if tx.return_date else None,
                    "status": eff_status,
                }
            )

        # Real timeline events (no synthetic activity entries)
        if tx.issue_date:
            timeline_events.append(
                (
                    tx.issue_date,
                    1,
                    tx.id,
                    {
                        "event_type": "BORROWED",
                        "label": "Borrowed Book",
                        "date": tx.issue_date.isoformat(),
                        "date_display": tx.issue_date.strftime("%b %d, %Y"),
                        "book_id": tx.book_id,
                        "book_title": title,
                        "author": author,
                        "category": category_name,
                        "transaction_code": tx.transaction_code,
                        "detail": f"Due {tx.due_date.strftime('%b %d, %Y')}" if tx.due_date else "",
                    },
                )
            )
        if tx.is_returned and tx.return_date:
            was_late = bool(tx.due_date and tx.return_date > tx.due_date)
            timeline_events.append(
                (
                    tx.return_date,
                    2,  # Returned event sorts above Borrowed on the same day
                    tx.id,
                    {
                        "event_type": "RETURNED",
                        "label": "Completed & Returned",
                        "date": tx.return_date.isoformat(),
                        "date_display": tx.return_date.strftime("%b %d, %Y"),
                        "book_id": tx.book_id,
                        "book_title": title,
                        "author": author,
                        "category": category_name,
                        "transaction_code": tx.transaction_code,
                        "detail": "Returned after due date" if was_late else "Completed on schedule",
                    },
                )
            )

    # Sort timeline newest first
    timeline_events.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    timeline = [entry[3] for entry in timeline_events[:15]]

    # Top category & favourite authors (deterministic ordering on ties)
    sorted_categories = sorted(category_counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))
    sorted_authors = sorted(author_counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))

    most_read_category = (
        {"name": sorted_categories[0][0], "count": sorted_categories[0][1]}
        if sorted_categories
        else None
    )
    favourite_authors = [
        {"name": name, "count": cnt}
        for name, cnt in sorted_authors[:3]
    ]

    # Monthly charts (6-month rolling window + cumulative progression over window)
    monthly_borrowed_series = [monthly_borrowed_map.get(k, 0) for k in window_keys]
    monthly_returned_series = [monthly_returned_map.get(k, 0) for k in window_keys]

    first_window_key = window_keys[0]
    prior_borrowed = sum(cnt for m, cnt in monthly_borrowed_map.items() if m < first_window_key)
    prior_returned = sum(cnt for m, cnt in monthly_returned_map.items() if m < first_window_key)
    cumulative_borrowed_series: list[int] = []
    cumulative_returned_series: list[int] = []
    running_b = prior_borrowed
    running_r = prior_returned
    for b_cnt, r_cnt in zip(monthly_borrowed_series, monthly_returned_series):
        running_b += b_cnt
        running_r += r_cnt
        cumulative_borrowed_series.append(running_b)
        cumulative_returned_series.append(running_r)

    # Monthly reading goal & milestones
    goal_row = ReadingGoal.query.filter_by(student_id=student.id, goal_month=month_key).first()
    target_books = goal_row.target_books if goal_row else None
    if target_books and target_books > 0:
        raw_pct = round((completed_this_month / float(target_books)) * 100.0, 1)
        completion_pct = min(100, int(round((completed_this_month / float(target_books)) * 100.0)))
        remaining_books = max(0, target_books - completed_this_month)
        goal_achieved = completed_this_month >= target_books
    else:
        raw_pct = 0.0
        completion_pct = 0
        remaining_books = 0
        goal_achieved = False

    milestones = _build_milestones(
        total_returned=total_returned,
        completed_this_month=completed_this_month,
        target_books=target_books,
    )

    return {
        "has_history": total_borrowed > 0,
        "summary": {
            "total_borrowed": total_borrowed,
            "currently_borrowed": currently_borrowed,
            "total_returned": total_returned,
            "overdue_count": overdue_count,
            "most_read_category": most_read_category,
            "favourite_authors": favourite_authors,
            "recent_activity_count": recent_activity_count,
            "recent_borrows": recent_borrows,
        },
        "charts": {
            "monthly_activity": {
                "labels": window_labels,
                "borrowed": monthly_borrowed_series,
                "returned": monthly_returned_series,
            },
            "category_distribution": {
                "labels": [k for k, _ in sorted_categories[:6]],
                "counts": [v for _, v in sorted_categories[:6]],
            },
            "author_preferences": {
                "labels": [k for k, _ in sorted_authors[:6]],
                "counts": [v for _, v in sorted_authors[:6]],
            },
            "activity_over_time": {
                "labels": window_labels,
                "cumulative_borrowed": cumulative_borrowed_series,
                "cumulative_returned": cumulative_returned_series,
            },
        },
        "goal": {
            "month_key": month_key,
            "month_label": month_label,
            "goal_is_set": goal_row is not None,
            "target_books": target_books,
            "completed_this_month": completed_this_month,
            "in_progress_this_month": in_progress_this_month,
            "completion_pct": completion_pct,
            "raw_pct": raw_pct,
            "remaining_books": remaining_books,
            "goal_achieved": goal_achieved,
            "completed_milestones_count": sum(1 for m in milestones if m["achieved"]),
            "total_milestones_count": len(milestones),
            "milestones": milestones,
        },
        "timeline": timeline,
    }


def upsert_monthly_reading_goal(
    student: Student,
    target_books: int,
    as_of: Optional[date] = None,
) -> ReadingGoal:
    """Create or update a student's monthly reading goal (`1..50` completed books)."""
    if not isinstance(target_books, int) or isinstance(target_books, bool):
        raise ValueError("Monthly reading goal must be a whole number.")
    if target_books < MIN_GOAL_BOOKS or target_books > MAX_GOAL_BOOKS:
        raise ValueError(f"Monthly reading goal must be between {MIN_GOAL_BOOKS} and {MAX_GOAL_BOOKS} books.")

    today = as_of or date.today()
    month_key = today.strftime("%Y-%m")

    goal = ReadingGoal.query.filter_by(student_id=student.id, goal_month=month_key).first()
    if goal is None:
        goal = ReadingGoal(
            student_id=student.id,
            goal_month=month_key,
            target_books=target_books,
        )
        db.session.add(goal)
    else:
        goal.target_books = target_books

    db.session.commit()
    return goal
