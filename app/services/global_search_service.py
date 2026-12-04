"""
Role-Aware Global Search Service (Phase 13).

Enforces strict backend role boundaries:
- STUDENT: catalog books, categories, personal borrowing records, personal notifications
- LIBRARIAN: catalog books, categories, registered students, borrowing records, operational reports
- ADMIN: catalog books, categories, students, librarians, borrowing records, audit logs, reports
"""

from typing import Any

from sqlalchemy import func, or_
from sqlalchemy.orm import joinedload

from app import db
from app.models.activity_log import ActivityLog
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.category import Category
from app.models.librarian import Librarian
from app.models.notification import StudentNotification
from app.models.student import Student
from app.models.user import User
from app.services.report_service import REPORT_TYPES
from app.services.smart_search_service import sanitize_search_query, smart_search_books


def global_search(user: User, raw_query: str, limit_per_section: int = 5) -> dict[str, Any]:
    """
    Execute a unified role-scoped search across authorized library records.
    """
    q = sanitize_search_query(raw_query)
    lim = min(max(1, int(limit_per_section or 5)), 12)
    sections: dict[str, list[dict[str, Any]]] = {}

    if not user or not getattr(user, "is_active", False):
        return {"query": q, "total_hits": 0, "sections": sections, "role": "GUEST"}

    if not q:
        return {"query": "", "total_hits": 0, "sections": sections, "role": user.role}

    pattern = f"%{q}%"
    is_admin = user.role == User.ROLE_ADMIN
    is_librarian = user.role == User.ROLE_LIBRARIAN
    is_student = user.role == User.ROLE_STUDENT

    # 1. Catalog Books (all authenticated roles)
    book_res = smart_search_books(search=q, page=1, per_page=lim, paginate=True)
    sections["books"] = [
        {
            "id": b.id,
            "title": b.title,
            "subtitle": f"{b.author} • {b.category.name if b.category else 'General'} ({b.publication_year})",
            "meta": f"ISBN {b.isbn} • {b.available_copies}/{b.total_copies} available",
            "available": b.is_available,
            "detail_endpoint": "student.book_detail" if is_student else "books.book_detail",
            "detail_param": ("book_id", b.id),
        }
        for b in book_res["books"]
    ]

    # 2. Categories (all authenticated roles)
    cat_rows = (
        Category.query.filter(or_(Category.name.ilike(pattern), Category.description.ilike(pattern)))
        .order_by(Category.name.asc())
        .limit(lim)
        .all()
    )
    cat_ids = [c.id for c in cat_rows]
    cat_counts: dict[int, int] = {}
    if cat_ids:
        cat_counts = {
            cid: int(cnt)
            for cid, cnt in db.session.query(Book.category_id, func.count(Book.id))
            .filter(Book.category_id.in_(cat_ids))
            .group_by(Book.category_id)
            .all()
        }
    sections["categories"] = [
        {
            "id": c.id,
            "title": c.name,
            "subtitle": c.description or "Book Category",
            "meta": f"{cat_counts.get(c.id, 0)} title(s)",
        }
        for c in cat_rows
    ]

    # 3. Student-specific scoped borrowing & notifications
    if is_student and user.student:
        stu = user.student
        stu_issues = (
            BookIssue.query.join(Book, BookIssue.book_id == Book.id)
            .options(joinedload(BookIssue.book))
            .filter(
                BookIssue.student_id == stu.id,
                or_(
                    BookIssue.transaction_code.ilike(pattern),
                    Book.title.ilike(pattern),
                    Book.author.ilike(pattern),
                    Book.isbn.ilike(pattern),
                ),
            )
            .order_by(BookIssue.issue_date.desc(), BookIssue.id.desc())
            .limit(lim)
            .all()
        )
        sections["borrowing"] = [
            {
                "id": tx.id,
                "title": f"{tx.transaction_code} — {tx.book.title if tx.book else 'Book'}",
                "subtitle": f"Issued {tx.issue_date.isoformat()} • Due {tx.due_date.isoformat()}",
                "meta": tx.effective_status(),
            }
            for tx in stu_issues
        ]

        stu_notes = (
            StudentNotification.query.filter(
                StudentNotification.student_id == stu.id,
                StudentNotification.is_dismissed.is_(False),
                or_(
                    StudentNotification.title.ilike(pattern),
                    StudentNotification.message.ilike(pattern),
                ),
            )
            .order_by(StudentNotification.created_at.desc(), StudentNotification.id.desc())
            .limit(lim)
            .all()
        )
        sections["notifications"] = [
            {
                "id": n.id,
                "title": n.title,
                "subtitle": n.message[:140],
                "meta": "Unread" if not n.is_read else "Read",
            }
            for n in stu_notes
        ]

    # 4. Staff (ADMIN & LIBRARIAN) searches: Students, Borrowing Records, Reports
    if is_admin or is_librarian:
        stu_rows = (
            Student.query.join(User, Student.user_id == User.id)
            .options(joinedload(Student.user))
            .filter(
                User.role == User.ROLE_STUDENT,
                or_(
                    User.full_name.ilike(pattern),
                    User.email.ilike(pattern),
                    Student.student_id.ilike(pattern),
                    Student.roll_number.ilike(pattern),
                    Student.department.ilike(pattern),
                ),
            )
            .order_by(User.full_name.asc())
            .limit(lim)
            .all()
        )
        sections["students"] = [
            {
                "id": s.id,
                "title": f"{s.user.full_name} ({s.display_student_id})",
                "subtitle": f"{s.department} • Roll {s.roll_number}",
                "meta": "Active" if s.user.is_active else "Inactive",
            }
            for s in stu_rows
        ]

        all_issues = (
            BookIssue.query.join(Student, BookIssue.student_id == Student.id)
            .join(User, Student.user_id == User.id)
            .join(Book, BookIssue.book_id == Book.id)
            .options(joinedload(BookIssue.student).joinedload(Student.user), joinedload(BookIssue.book))
            .filter(
                or_(
                    BookIssue.transaction_code.ilike(pattern),
                    User.full_name.ilike(pattern),
                    Student.student_id.ilike(pattern),
                    Book.title.ilike(pattern),
                    Book.isbn.ilike(pattern),
                )
            )
            .order_by(BookIssue.issue_date.desc(), BookIssue.id.desc())
            .limit(lim)
            .all()
        )
        sections["borrowing"] = [
            {
                "id": tx.id,
                "title": f"{tx.transaction_code} — {tx.book.title if tx.book else 'Book'}",
                "subtitle": f"{tx.student.user.full_name if tx.student and tx.student.user else 'Student'} ({tx.student.display_student_id if tx.student else ''})",
                "meta": tx.effective_status(),
            }
            for tx in all_issues
        ]

        q_low = q.lower()
        sections["reports"] = [
            {
                "key": rkey,
                "title": rlabel,
                "subtitle": "Reports & Analytics Module",
                "meta": "Available",
            }
            for rkey, rlabel in REPORT_TYPES.items()
            if q_low in rkey or q_low in rlabel.lower() or "report" in q_low
        ]

    # 5. ADMIN-ONLY searches: Librarians & Audit Logs
    if is_admin:
        lib_rows = (
            User.query.outerjoin(Librarian, Librarian.user_id == User.id)
            .options(joinedload(User.librarian))
            .filter(
                User.role == User.ROLE_LIBRARIAN,
                or_(
                    User.full_name.ilike(pattern),
                    User.email.ilike(pattern),
                    Librarian.staff_id.ilike(pattern),
                    Librarian.department.ilike(pattern),
                ),
            )
            .order_by(User.full_name.asc())
            .limit(lim)
            .all()
        )
        sections["librarians"] = [
            {
                "id": u.id,
                "title": f"{u.full_name} ({u.librarian.display_staff_id if u.librarian else f'LIB-{u.id:04d}'})",
                "subtitle": f"{u.email} • {u.librarian.department if u.librarian else 'Library Staff'}",
                "meta": "Active" if u.is_active else "Inactive",
            }
            for u in lib_rows
        ]

        log_rows = (
            ActivityLog.query.filter(
                or_(
                    ActivityLog.actor_name.ilike(pattern),
                    ActivityLog.actor_email.ilike(pattern),
                    ActivityLog.action.ilike(pattern),
                    ActivityLog.description.ilike(pattern),
                )
            )
            .order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
            .limit(lim)
            .all()
        )
        sections["audit_logs"] = [
            {
                "id": log.id,
                "title": f"{log.action_label} — {log.actor_name}",
                "subtitle": log.description,
                "meta": log.created_at.strftime("%Y-%m-%d %H:%M UTC") if log.created_at else "",
            }
            for log in log_rows
        ]

    total_hits = sum(len(items) for items in sections.values())
    return {
        "query": q,
        "total_hits": total_hits,
        "sections": sections,
        "role": user.role,
    }
