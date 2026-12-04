"""
Student Management Backend Service (Phase 3.3).

Handles server-side search, filtering, pagination, summary counts,
and optional circulation summary lookups without fabricating records.
"""

from datetime import date
from typing import Any, Dict, List

from sqlalchemy import func, inspect, or_, text
from sqlalchemy.orm import joinedload

from app import db
from app.models.student import Student
from app.models.user import User
from app.services.analytics import _active_issue_sql_filter, _get_table_columns, _resolve_issue_table


def get_student_summary_counts() -> Dict[str, int]:
    """Return total, active, and inactive student counts from the database."""
    total = (
        db.session.query(func.count(func.distinct(Student.id)))
        .join(User, Student.user_id == User.id)
        .filter(User.role == User.ROLE_STUDENT)
        .scalar()
        or 0
    )
    active = (
        db.session.query(func.count(func.distinct(Student.id)))
        .join(User, Student.user_id == User.id)
        .filter(User.role == User.ROLE_STUDENT, User.is_active.is_(True))
        .scalar()
        or 0
    )
    inactive = (
        db.session.query(func.count(func.distinct(Student.id)))
        .join(User, Student.user_id == User.id)
        .filter(User.role == User.ROLE_STUDENT, User.is_active.is_(False))
        .scalar()
        or 0
    )
    return {
        "total": int(total),
        "active": int(active),
        "inactive": int(inactive),
    }


def get_student_filter_options() -> Dict[str, List[str]]:
    """Fetch distinct departments and academic years for dropdown filters."""
    dept_rows = (
        db.session.query(Student.department)
        .distinct()
        .order_by(Student.department.asc())
        .all()
    )
    year_rows = (
        db.session.query(Student.academic_year)
        .distinct()
        .order_by(Student.academic_year.asc())
        .all()
    )
    return {
        "departments": [row[0] for row in dept_rows if row[0]],
        "academic_years": [row[0] for row in year_rows if row[0]],
    }


def search_students_paginated(
    search_query: str = "",
    department: str = "",
    academic_year: str = "",
    status: str = "",
    sort_by: str = "newest",
    page: int = 1,
    per_page: int = 10,
):
    """
    Search and filter student records on the server with pagination.
    Supports combining search (name, email, student_id, roll_number) with
    department, academic_year, and account status filters.
    """
    query = (
        Student.query.join(User, Student.user_id == User.id)
        .options(joinedload(Student.user))
        .filter(User.role == User.ROLE_STUDENT)
    )

    cleaned_q = (search_query or "").strip()
    if cleaned_q:
        pattern = f"%{cleaned_q}%"
        conditions = [
            User.full_name.ilike(pattern),
            User.email.ilike(pattern),
            Student.student_id.ilike(pattern),
            Student.roll_number.ilike(pattern),
        ]
        # Allow matching numeric primary key or fallback STU-0001 format
        if cleaned_q.isdigit():
            conditions.append(Student.id == int(cleaned_q))
        elif cleaned_q.upper().startswith("STU-") and cleaned_q[4:].isdigit():
            conditions.append(Student.id == int(cleaned_q[4:]))

        query = query.filter(or_(*conditions))

    cleaned_dept = (department or "").strip()
    if cleaned_dept:
        query = query.filter(Student.department == cleaned_dept)

    cleaned_year = (academic_year or "").strip()
    if cleaned_year:
        query = query.filter(Student.academic_year == cleaned_year)

    cleaned_status = (status or "").strip().lower()
    if cleaned_status == "active":
        query = query.filter(User.is_active.is_(True))
    elif cleaned_status == "inactive":
        query = query.filter(User.is_active.is_(False))

    sort_key = (sort_by or "newest").strip().lower()
    if sort_key == "oldest":
        query = query.order_by(User.created_at.asc(), Student.id.asc())
    elif sort_key == "name_asc":
        query = query.order_by(User.full_name.asc(), Student.id.asc())
    elif sort_key == "name_desc":
        query = query.order_by(User.full_name.desc(), Student.id.desc())
    elif sort_key == "student_id":
        query = query.order_by(Student.student_id.asc(), Student.id.asc())
    else:
        query = query.order_by(User.created_at.desc(), Student.id.desc())

    safe_per_page = min(max(1, int(per_page or 10)), 50)
    return query.paginate(page=max(1, page), per_page=safe_per_page, error_out=False)


def get_student_borrowing_summary(student: Student) -> Dict[str, Any]:
    """
    Return real borrowing stats & history for a student if the Issue & Return
    table exists in the database; otherwise return an honest 'Not Available Yet' state.
    """
    existing_tables = set(inspect(db.engine).get_table_names())
    issue_table = _resolve_issue_table(existing_tables)

    if not issue_table:
        return {
            "available": False,
            "total_borrowed": None,
            "currently_borrowed": None,
            "overdue_books": None,
            "history": [],
        }

    issue_cols = _get_table_columns(issue_table)
    active_filter = _active_issue_sql_filter(issue_cols)
    id_col = "student_id" if "student_id" in issue_cols else (
        "user_id" if "user_id" in issue_cols else None
    )
    if not id_col:
        return {
            "available": False,
            "total_borrowed": None,
            "currently_borrowed": None,
            "overdue_books": None,
            "history": [],
        }

    if "book_issues" in existing_tables and "books" in existing_tables and "library_settings" in existing_tables:
        from decimal import Decimal
        from sqlalchemy.orm import joinedload
        from app.models.book_issue import BookIssue
        from app.models.library_rule import LibraryRule
        from app.services.circulation_service import sync_overdue_statuses

        sync_overdue_statuses()
        rules = LibraryRule.get_active_rules()
        today_dt = date.today()

        all_tx = (
            BookIssue.query.options(joinedload(BookIssue.book))
            .filter(BookIssue.student_id == student.id)
            .order_by(BookIssue.issue_date.desc(), BookIssue.id.desc())
            .all()
        )

        current_loans = []
        past_history = []
        overdue_records = []
        history = []
        outstanding_total = Decimal("0.00")
        paid_total = Decimal("0.00")

        for tx in all_tx:
            eff_status = tx.effective_status(as_of=today_dt)
            days_late = tx.overdue_days(as_of=today_dt)
            fine_due = tx.computed_fine(as_of=today_dt, fine_rate=rules.fine_rate_decimal)
            paid = tx.paid_amount
            outstanding = max(Decimal("0.00"), fine_due - paid).quantize(Decimal("0.01"))
            outstanding_total += outstanding
            paid_total += paid

            item = {
                "id": tx.id,
                "transaction_code": tx.transaction_code,
                "book_id": tx.book_id,
                "book_title": tx.book.title if tx.book else f"Book #{tx.book_id}",
                "book_isbn": tx.book.isbn if tx.book else "—",
                "issue_date": tx.issue_date.isoformat(),
                "due_date": tx.due_date.isoformat(),
                "return_date": tx.return_date.isoformat() if tx.return_date else None,
                "status": eff_status,
                "overdue_days": days_late,
                "fine_amount": f"{fine_due:.2f}",
                "paid_amount": f"{paid:.2f}",
                "outstanding_fine": f"{outstanding:.2f}",
                "has_outstanding_fine": outstanding > Decimal("0.00"),
            }
            history.append(item)
            if tx.is_returned:
                past_history.append(item)
            else:
                current_loans.append(item)
                if eff_status == BookIssue.STATUS_OVERDUE:
                    overdue_records.append(item)

        return {
            "available": True,
            "total_borrowed": len(all_tx),
            "currently_borrowed": len(current_loans),
            "overdue_books": len(overdue_records),
            "outstanding_fines_total": f"{outstanding_total:.2f}",
            "total_fines_paid": f"{paid_total:.2f}",
            "current_loans": current_loans,
            "past_history": past_history,
            "overdue_records": overdue_records,
            "history": history,
        }

    target_id = student.id if id_col == "student_id" else student.user_id
    today_iso = date.today().isoformat()

    total_borrowed = (
        db.session.execute(
            text(f"SELECT COUNT(DISTINCT id) FROM {issue_table} WHERE {id_col} = :tid"),
            {"tid": target_id},
        ).scalar()
        or 0
    )
    currently_borrowed = (
        db.session.execute(
            text(
                f"SELECT COUNT(DISTINCT id) FROM {issue_table} "
                f"WHERE {id_col} = :tid AND {active_filter}"
            ),
            {"tid": target_id},
        ).scalar()
        or 0
    )
    overdue_books = 0
    if "due_date" in issue_cols:
        overdue_books = (
            db.session.execute(
                text(
                    f"SELECT COUNT(DISTINCT id) FROM {issue_table} "
                    f"WHERE {id_col} = :tid AND {active_filter} AND DATE(due_date) < :today"
                ),
                {"tid": target_id, "today": today_iso},
            ).scalar()
            or 0
        )

    select_cols = [c for c in ("id", "book_id", "issue_date", "due_date", "return_date", "status") if c in issue_cols]
    history = []
    if select_cols:
        rows = db.session.execute(
            text(
                f"SELECT {', '.join(select_cols)} FROM {issue_table} "
                f"WHERE {id_col} = :tid ORDER BY id DESC LIMIT 20"
            ),
            {"tid": target_id},
        ).mappings().all()
        history = [dict(r) for r in rows]

    return {
        "available": True,
        "total_borrowed": int(total_borrowed),
        "currently_borrowed": int(currently_borrowed),
        "overdue_books": int(overdue_books),
        "outstanding_fines_total": "0.00",
        "total_fines_paid": "0.00",
        "current_loans": [],
        "past_history": [],
        "overdue_records": [],
        "history": history,
    }

