"""
Student Portal Routes (Phase 7).

Provides:
- Separate Student Portal Login (/student/login) enforcing ROLE_STUDENT
- Student Dashboard (/student/dashboard)
- Browse Books & Book Details (/student/books, /student/books/<id>)
- My Borrowing History (/student/history)
- My Fines (/student/fines)
- Notifications (/student/notifications)
- My Profile & Secure Password Change (/student/profile)

All authenticated portal views enforce `@login_required` + `@student_required`
and strictly query `current_user.student` so no student can view another student's data.
"""

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user
from sqlalchemy.exc import SQLAlchemyError

from app import db
from app.forms.auth import LoginForm
from app.forms.student_portal import StudentPasswordChangeForm, StudentProfileUpdateForm
from app.models.activity_log import ActivityLog
from app.models.book import Book
from app.models.category import Category
from app.models.student import Student
from app.models.user import User
from app.routes.auth import get_role_dashboard_url
from app.services.audit_service import record_activity
from app.services.chatbot_service import (
    SUGGESTED_QUESTIONS,
    WELCOME_MESSAGE,
    generate_assistant_response,
    sanitize_chat_message,
)
from app.services.notification_service import (
    clear_read_notifications,
    dismiss_notification,
    get_student_notification_center,
    mark_all_notifications_as_read,
    mark_notification_as_read,
    update_notification_preferences,
)
from app.services.reading_intelligence_service import (
    get_student_reading_insights,
    upsert_monthly_reading_goal,
)
from app.services.recommendation_service import get_recommendations_for_student
from app.services.global_search_service import global_search
from app.services.smart_search_service import (
    get_popular_catalog_categories,
    get_search_suggestions,
    sanitize_search_query,
    smart_search_books,
)
from app.services.student_portal_service import (
    browse_catalog_books,
    get_student_borrowing_history,
    get_student_dashboard_data,
    get_student_fines_summary,
    get_student_notifications,
)
from app.utils.decorators import student_required
from app.utils.security import is_safe_redirect_url


student_bp = Blueprint("student", __name__, url_prefix="/student")


def _current_student() -> Student:
    """Return the authenticated student's profile row or abort safely."""
    student = getattr(current_user, "student", None)
    if not student or current_user.role != User.ROLE_STUDENT:
        abort(403)
    return student


@student_bp.context_processor
def inject_student_portal_globals():
    """Provide live unread notification counts to the student sidebar & topbar."""
    if current_user.is_authenticated and current_user.role == User.ROLE_STUDENT and current_user.student:
        notes = get_student_notifications(current_user.student)
        return {
            "student_unread_count": notes["unread_count"],
            "student_urgent_count": notes["urgent_count"],
        }
    return {"student_unread_count": 0, "student_urgent_count": 0}


@student_bp.route("/login", methods=["GET", "POST"])
def login():
    """Dedicated Student Portal login verifying role == STUDENT."""
    if current_user.is_authenticated:
        return redirect(get_role_dashboard_url(current_user.role))

    form = LoginForm()
    if form.validate_on_submit():
        normalized_email = form.email.data.strip().lower()
        user = User.query.filter_by(email=normalized_email).first()

        if user and user.check_password(form.password.data):
            if user.role != User.ROLE_STUDENT:
                record_activity(
                    action=ActivityLog.ACTION_LOGIN_FAILED,
                    description=f"Blocked non-student ({user.role}) sign-in attempt on Student Portal.",
                    user=user,
                    status=ActivityLog.STATUS_FAILED,
                    related_record_type="user",
                    related_record_id=user.id,
                )
                flash(
                    "This sign-in page is reserved for student accounts. "
                    "Please use the main SLMS login for Administrator or Librarian accounts.",
                    "warning",
                )
                return render_template("student/login.html", form=form)

            if not user.is_active:
                record_activity(
                    action=ActivityLog.ACTION_LOGIN_FAILED,
                    description="Student Portal login blocked: account is deactivated.",
                    user=user,
                    status=ActivityLog.STATUS_FAILED,
                    related_record_type="user",
                    related_record_id=user.id,
                )
                flash("This account has been deactivated. Please contact an administrator.", "danger")
                return render_template("student/login.html", form=form)

            login_user(user, remember=form.remember_me.data)
            record_activity(
                action=ActivityLog.ACTION_LOGIN_SUCCESS,
                description="Student signed in via Student Portal.",
                user=user,
                status=ActivityLog.STATUS_SUCCESS,
                related_record_type="user",
                related_record_id=user.id,
            )
            flash(f"Welcome back, {user.full_name}!", "success")

            next_page = request.args.get("next", "")
            if is_safe_redirect_url(next_page, host_url=request.host_url, allowed_prefixes=("/student",)):
                return redirect(next_page)
            return redirect(url_for("student.dashboard"))

        record_activity(
            action=ActivityLog.ACTION_LOGIN_FAILED,
            description=(
                "Student Portal failed login: invalid password."
                if user
                else "Student Portal failed login: unrecognized email address."
            ),
            user=user,
            actor_name=user.full_name if user else "Unknown User",
            actor_email=normalized_email,
            role=user.role if user else "GUEST",
            status=ActivityLog.STATUS_FAILED,
            related_record_type="user" if user else None,
            related_record_id=user.id if user else None,
        )
        flash("Invalid email address or password.", "danger")

    return render_template("student/login.html", form=form)


@student_bp.route("/dashboard")
@login_required
@student_required
def dashboard():
    """Student Dashboard showing real borrowing metrics, reading intelligence, AI recommendations, loans & alerts."""
    student = _current_student()
    overview = get_student_dashboard_data(student)
    notifications = get_student_notifications(student)
    rec_data = get_recommendations_for_student(student, limit=6)
    reading_insights = get_student_reading_insights(student)

    return render_template(
        "student/dashboard.html",
        user=current_user,
        student=student,
        overview=overview,
        recent_notifications=notifications["items"][:4],
        rec_data=rec_data,
        reading_insights=reading_insights,
        active_page="dashboard",
    )


@student_bp.route("/api/reading-insights")
def api_reading_insights():
    """JSON endpoint returning strictly student-scoped reading analytics, goals & timeline."""
    if not current_user.is_authenticated:
        return jsonify({"status": "error", "message": "Authentication required."}), 401
    if current_user.role != User.ROLE_STUDENT or not current_user.student:
        return jsonify({"status": "error", "message": "Student access required."}), 403

    payload = get_student_reading_insights(current_user.student)
    return jsonify({"status": "success", **payload})


@student_bp.route("/reading-goal", methods=["POST"])
def save_reading_goal():
    """Create or update the authenticated student's monthly reading goal."""
    is_json_req = request.is_json or (
        "application/json" in (request.headers.get("Accept") or "").lower()
    )
    if not current_user.is_authenticated:
        if is_json_req:
            return jsonify({"status": "error", "message": "Authentication required."}), 401
        return redirect(url_for("student.login"))
    if current_user.role != User.ROLE_STUDENT or not current_user.student:
        if is_json_req:
            return jsonify({"status": "error", "message": "Student access required."}), 403
        abort(403)

    student = current_user.student
    raw_target = (
        (request.get_json(silent=True) or {}).get("target_books")
        if request.is_json
        else request.form.get("target_books")
    )

    try:
        parsed_target = int(str(raw_target).strip()) if raw_target is not None else -1
        goal = upsert_monthly_reading_goal(student, parsed_target)
    except (ValueError, TypeError) as exc:
        msg = str(exc) if isinstance(exc, ValueError) else "Please enter a valid number of books (1–50)."
        if is_json_req:
            return jsonify({"status": "error", "message": msg}), 400
        flash(msg, "warning")
        return redirect(url_for("student.dashboard") + "#readingGoalCard")
    except SQLAlchemyError:
        db.session.rollback()
        if is_json_req:
            return jsonify({"status": "error", "message": "Unable to save reading goal."}), 500
        flash("Unable to save your reading goal right now. Please try again.", "danger")
        return redirect(url_for("student.dashboard") + "#readingGoalCard")

    insights = get_student_reading_insights(student)
    if is_json_req:
        return jsonify({"status": "success", "goal": insights["goal"], "target_books": goal.target_books})

    flash(f"Monthly reading goal saved: {goal.target_books} completed book(s) for {insights['goal']['month_label']}.", "success")
    return redirect(url_for("student.dashboard") + "#readingGoalCard")


@student_bp.route("/api/recommendations")
def api_recommendations():
    """JSON endpoint returning personalized AI recommendations for the logged-in student."""
    if not current_user.is_authenticated:
        return jsonify({"status": "error", "message": "Authentication required."}), 401
    if current_user.role != User.ROLE_STUDENT or not current_user.student:
        return jsonify({"status": "error", "message": "Student access required."}), 403

    limit = request.args.get("limit", 6, type=int) or 6
    limit = min(max(1, limit), 12)
    payload = get_recommendations_for_student(current_user.student, limit=limit)
    return jsonify({"status": "success", **payload})


@student_bp.route("/assistant")
@login_required
@student_required
def assistant():
    """AI Library Assistant Chatbot page inside the Student Portal."""
    student = _current_student()
    chat_history = list(session.get("assistant_chat_history", []))
    return render_template(
        "student/assistant.html",
        user=current_user,
        student=student,
        welcome_message=WELCOME_MESSAGE,
        suggested_questions=SUGGESTED_QUESTIONS,
        chat_history=chat_history,
        active_page="assistant",
    )


@student_bp.route("/api/assistant/ask", methods=["POST"])
def api_assistant_ask():
    """JSON chatbot endpoint strictly scoped to the authenticated student."""
    if not current_user.is_authenticated:
        return jsonify({"status": "error", "message": "Authentication required."}), 401
    if current_user.role != User.ROLE_STUDENT or not current_user.student:
        return jsonify({"status": "error", "message": "Student access required."}), 403

    payload = request.get_json(silent=True)
    raw_msg = payload.get("message") if isinstance(payload, dict) else request.form.get("message")
    cleaned_msg = sanitize_chat_message(raw_msg)
    if not cleaned_msg:
        return jsonify({"status": "error", "message": "Please enter a question for the assistant."}), 400

    try:
        result = generate_assistant_response(current_user.student, cleaned_msg)
    except ValueError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 400

    # Persist lightweight UI turn summary in user session (no passwords, tokens, or extra PII)
    history = list(session.get("assistant_chat_history", []))
    history.append({"role": "user", "text": cleaned_msg, "books": []})
    history.append(
        {
            "role": "assistant",
            "text": result["reply"],
            "books": result["books"],
            "timestamp": result["timestamp"],
        }
    )
    session["assistant_chat_history"] = history[-16:]

    return jsonify({"status": "success", "user_message": cleaned_msg, **result})


@student_bp.route("/api/assistant/clear", methods=["POST"])
def api_assistant_clear():
    """Clear active chatbot conversation stored in the student session."""
    if not current_user.is_authenticated:
        return jsonify({"status": "error", "message": "Authentication required."}), 401
    if current_user.role != User.ROLE_STUDENT or not current_user.student:
        return jsonify({"status": "error", "message": "Student access required."}), 403

    session.pop("assistant_chat_history", None)
    return jsonify({"status": "success"})


def _record_recent_search(query_text: str) -> list[str]:
    """Store recent unique smart search queries in the current user session."""
    cleaned = sanitize_search_query(query_text)
    history = list(session.get("recent_book_searches", []))
    if cleaned:
        history = [q for q in history if q.lower() != cleaned.lower()]
        history.insert(0, cleaned)
        history = history[:6]
        session["recent_book_searches"] = history
    return history


@student_bp.route("/books")
@login_required
@student_required
def browse_books():
    """Browse library catalog powered by Phase 9.2 + Phase 13 AI Smart Book Search."""
    search = sanitize_search_query(request.args.get("q", "", type=str))
    category_id = request.args.get("category", 0, type=int)
    availability = request.args.get("availability", "", type=str).strip().lower()
    year_from = request.args.get("year_from", type=int)
    year_to = request.args.get("year_to", type=int)
    sort_by = request.args.get("sort", "relevance", type=str).strip().lower()
    page = request.args.get("page", 1, type=int) or 1
    per_page = request.args.get("per_page", 12, type=int) or 12
    per_page = max(6, min(per_page, 48))

    recent_searches = _record_recent_search(search) if search else list(session.get("recent_book_searches", []))
    search_result = smart_search_books(
        search=search,
        category_id=category_id or None,
        availability=availability,
        year_from=year_from,
        year_to=year_to,
        sort_by=sort_by,
        page=max(1, page),
        per_page=per_page,
        paginate=True,
    )
    categories = Category.query.order_by(Category.name.asc()).all()
    popular_categories = get_popular_catalog_categories(limit=5)
    suggestions = get_search_suggestions(
        prefix=search,
        limit=6,
        category_id=category_id or None,
        availability=availability,
    )

    return render_template(
        "student/books.html",
        user=current_user,
        student=_current_student(),
        books=search_result["books"],
        pagination=search_result["pagination"],
        search_result=search_result,
        categories=categories,
        popular_categories=popular_categories,
        suggestions=suggestions,
        recent_searches=recent_searches,
        search=search,
        selected_category=category_id,
        selected_availability=availability,
        year_from=year_from,
        year_to=year_to,
        selected_sort=search_result["sort_by"],
        per_page=search_result["per_page"],
        active_page="books",
    )


@student_bp.route("/api/search")
def api_smart_search():
    """JSON Smart Book Search endpoint for live student search UI."""
    if not current_user.is_authenticated:
        return jsonify({"status": "error", "message": "Authentication required."}), 401
    if current_user.role != User.ROLE_STUDENT or not current_user.student:
        return jsonify({"status": "error", "message": "Student access required."}), 403

    search = sanitize_search_query(request.args.get("q", "", type=str))
    category_id = request.args.get("category", 0, type=int)
    availability = request.args.get("availability", "", type=str).strip().lower()
    year_from = request.args.get("year_from", type=int)
    year_to = request.args.get("year_to", type=int)
    sort_by = request.args.get("sort", "relevance", type=str).strip().lower()
    page = request.args.get("page", 1, type=int) or 1
    per_page = request.args.get("per_page", 12, type=int) or 12
    per_page = max(6, min(per_page, 48))

    recent_searches = _record_recent_search(search) if search else list(session.get("recent_book_searches", []))
    search_result = smart_search_books(
        search=search,
        category_id=category_id or None,
        availability=availability,
        year_from=year_from,
        year_to=year_to,
        sort_by=sort_by,
        page=max(1, page),
        per_page=per_page,
        paginate=True,
    )
    match_reasons = search_result["match_reasons"]

    serialized_books = [
        {
            "id": b.id,
            "title": b.title,
            "author": b.author,
            "isbn": b.isbn,
            "publication_year": b.publication_year,
            "category": b.category.name if b.category else "General",
            "description": b.description or "",
            "cover_image": b.cover_image,
            "available_copies": b.available_copies,
            "total_copies": b.total_copies,
            "is_available": b.is_available,
            "match_reason": match_reasons.get(b.id, ""),
        }
        for b in search_result["books"]
    ]

    return jsonify(
        {
            "status": "success",
            "query": search_result["query"],
            "total": search_result["total"],
            "page": search_result["page"],
            "pages": search_result["pages"],
            "per_page": search_result["per_page"],
            "sort_by": search_result["sort_by"],
            "year_from": year_from,
            "year_to": year_to,
            "extracted_terms": search_result["extracted_terms"],
            "spelling_corrections": search_result["spelling_corrections"],
            "synonyms_used": search_result["synonyms_used"],
            "recent_searches": recent_searches,
            "books": serialized_books,
        }
    )


@student_bp.route("/search")
@login_required
@student_required
def global_search_page():
    """Student-scoped Global Search across catalog books, categories, personal borrowing & notifications."""
    query = sanitize_search_query(request.args.get("q", "", type=str))
    if query:
        _record_recent_search(query)
    results = global_search(current_user._get_current_object(), query, limit_per_section=6)
    return render_template(
        "student/global_search.html",
        user=current_user,
        student=_current_student(),
        results=results,
        query=results["query"],
        active_page="global_search",
    )


@student_bp.route("/api/global-search")
def api_global_search():
    """JSON Global Search endpoint strictly isolated to STUDENT scope."""
    if not current_user.is_authenticated:
        return jsonify({"status": "error", "message": "Authentication required."}), 401
    if current_user.role != User.ROLE_STUDENT or not current_user.student:
        return jsonify({"status": "error", "message": "Student access required."}), 403

    query = sanitize_search_query(request.args.get("q", "", type=str))
    results = global_search(current_user._get_current_object(), query, limit_per_section=5)
    return jsonify({"status": "success", **results}), 200


@student_bp.route("/api/search/suggestions")
def api_search_suggestions():
    """JSON autocomplete suggestions derived from real catalog titles, authors, and categories."""
    if not current_user.is_authenticated:
        return jsonify({"status": "error", "message": "Authentication required."}), 401
    if current_user.role != User.ROLE_STUDENT or not current_user.student:
        return jsonify({"status": "error", "message": "Student access required."}), 403

    prefix = sanitize_search_query(request.args.get("q", "", type=str))
    return jsonify(
        {
            "status": "success",
            "suggestions": get_search_suggestions(prefix=prefix, limit=8),
        }
    )


@student_bp.route("/api/search/clear-history", methods=["POST"])
@login_required
@student_required
def clear_search_history():
    """Clear recent book search history stored in session."""
    session.pop("recent_book_searches", None)
    return jsonify({"status": "success"})


@student_bp.route("/books/<int:book_id>")
@login_required
@student_required
def book_detail(book_id: int):
    """Read-only book details page inside the Student Portal."""
    book = Book.query.get_or_404(book_id)
    return render_template(
        "student/book_detail.html",
        user=current_user,
        student=_current_student(),
        book=book,
        active_page="books",
    )


@student_bp.route("/history")
@login_required
@student_required
def borrowing_history():
    """Student's own currently borrowed books and past borrowing history."""
    student = _current_student()
    status_filter = request.args.get("status", "", type=str).strip().upper()
    search = sanitize_search_query(request.args.get("q", "", type=str))
    sort_by = request.args.get("sort", "newest", type=str).strip().lower()
    page = request.args.get("page", 1, type=int) or 1
    per_page = request.args.get("per_page", 12, type=int) or 12
    per_page = max(5, min(per_page, 50))

    data = get_student_borrowing_history(
        student,
        status_filter=status_filter,
        search=search,
        sort_by=sort_by,
        page=max(1, page),
        per_page=per_page,
    )

    return render_template(
        "student/history.html",
        user=current_user,
        student=student,
        data=data,
        pagination=data["pagination"],
        search=search,
        selected_status=status_filter,
        selected_sort=sort_by,
        per_page=per_page,
        active_page="history",
    )


@student_bp.route("/fines")
@login_required
@student_required
def my_fines():
    """Student's own overdue fines, reasons, and verified payment receipts."""
    student = _current_student()
    fines_data = get_student_fines_summary(student)

    return render_template(
        "student/fines.html",
        user=current_user,
        student=student,
        fines_data=fines_data,
        active_page="fines",
    )


@student_bp.route("/notifications")
@login_required
@student_required
def notifications():
    """Smart Notification Center: all/unread/read alerts + search/filter/sort/pagination."""
    student = _current_student()
    filter_tab = request.args.get("tab", "all", type=str).strip().lower()
    search = sanitize_search_query(request.args.get("q", "", type=str))
    notif_type = request.args.get("type", "all", type=str).strip().upper()
    sort_by = request.args.get("sort", "unread_first", type=str).strip().lower()
    page = request.args.get("page", 1, type=int) or 1
    per_page = request.args.get("per_page", 15, type=int) or 15
    per_page = max(5, min(per_page, 50))

    notes_data = get_student_notification_center(
        student,
        filter_tab=filter_tab,
        search=search,
        notif_type=notif_type,
        sort_by=sort_by,
        page=max(1, page),
        per_page=per_page,
    )

    return render_template(
        "student/notifications.html",
        user=current_user,
        student=student,
        notes_data=notes_data,
        pagination=notes_data["pagination"],
        search=search,
        selected_type=notif_type,
        selected_sort=sort_by,
        per_page=per_page,
        active_page="notifications",
    )


@student_bp.route("/api/notifications")
def api_notifications():
    """JSON endpoint returning student-isolated notifications and unread counts."""
    if not current_user.is_authenticated:
        return jsonify({"status": "error", "message": "Authentication required."}), 401
    if current_user.role != User.ROLE_STUDENT or not current_user.student:
        return jsonify({"status": "error", "message": "Student access required."}), 403

    filter_tab = request.args.get("tab", "all", type=str).strip().lower()
    search = sanitize_search_query(request.args.get("q", "", type=str))
    notif_type = request.args.get("type", "all", type=str).strip().upper()
    sort_by = request.args.get("sort", "unread_first", type=str).strip().lower()
    page = request.args.get("page", 1, type=int) or 1
    per_page = request.args.get("per_page", 15, type=int) or 15
    per_page = max(5, min(per_page, 50))

    notes_data = get_student_notification_center(
        current_user.student,
        filter_tab=filter_tab,
        search=search,
        notif_type=notif_type,
        sort_by=sort_by,
        page=max(1, page),
        per_page=per_page,
    )
    return jsonify(
        {
            "status": "success",
            "filter_tab": notes_data["filter_tab"],
            "total_count": notes_data["total_count"],
            "filtered_count": notes_data["filtered_count"],
            "unread_count": notes_data["unread_count"],
            "read_count": notes_data["read_count"],
            "urgent_count": notes_data["urgent_count"],
            "preferences": notes_data["preferences"],
            "items": notes_data["items"],
        }
    )


@student_bp.route("/notifications/<int:notif_id>/read", methods=["POST"])
@login_required
@student_required
def mark_notification_read(notif_id: int):
    """Mark one student notification as read (rejects accessing another student's ID)."""
    student = _current_student()
    notif = mark_notification_as_read(student.id, notif_id)
    if not notif:
        abort(404)

    if request.is_json or "application/json" in (request.headers.get("Accept") or "").lower():
        state = get_student_notification_center(student)
        return jsonify({"status": "success", "unread_count": state["unread_count"]})

    next_tab = request.form.get("tab", "all").strip().lower()
    return redirect(url_for("student.notifications", tab=next_tab))


@student_bp.route("/notifications/mark-all-read", methods=["POST"])
@login_required
@student_required
def mark_all_read():
    """Mark all unread notifications belonging to the logged-in student as read."""
    student = _current_student()
    updated = mark_all_notifications_as_read(student.id)

    if request.is_json or "application/json" in (request.headers.get("Accept") or "").lower():
        return jsonify({"status": "success", "updated_count": updated, "unread_count": 0})

    flash(f"Marked {updated} notification(s) as read.", "success")
    return redirect(url_for("student.notifications", tab=request.form.get("tab", "all")))


@student_bp.route("/notifications/<int:notif_id>/delete", methods=["POST"])
@login_required
@student_required
def delete_notification(notif_id: int):
    """Dismiss/clear a notification owned by the current student."""
    student = _current_student()
    ok = dismiss_notification(student.id, notif_id)
    if not ok:
        abort(404)

    if request.is_json or "application/json" in (request.headers.get("Accept") or "").lower():
        state = get_student_notification_center(student)
        return jsonify({"status": "success", "unread_count": state["unread_count"]})

    flash("Notification removed.", "info")
    return redirect(url_for("student.notifications", tab=request.form.get("tab", "all")))


@student_bp.route("/notifications/clear-read", methods=["POST"])
@login_required
@student_required
def clear_read_notifs():
    """Clear all already-read notifications for the current student."""
    student = _current_student()
    removed = clear_read_notifications(student.id)
    flash(f"Cleared {removed} read notification(s).", "info")
    return redirect(url_for("student.notifications", tab=request.form.get("tab", "all")))


@student_bp.route("/notifications/preferences", methods=["POST"])
@login_required
@student_required
def save_notification_preferences():
    """Update optional reading recommendation, goal, and new-book preferences."""
    student = _current_student()
    if request.is_json:
        payload = request.get_json(silent=True) or {}
        en_recs = bool(payload.get("enable_recommendations", False))
        en_goals = bool(payload.get("enable_goal_reminders", False))
        en_new = bool(payload.get("enable_new_books", False))
    else:
        en_recs = request.form.get("enable_recommendations") in ("on", "1", "true", "True", "y")
        en_goals = request.form.get("enable_goal_reminders") in ("on", "1", "true", "True", "y")
        en_new = request.form.get("enable_new_books") in ("on", "1", "true", "True", "y")

    prefs = update_notification_preferences(
        student,
        enable_recommendations=en_recs,
        enable_goal_reminders=en_goals,
        enable_new_books=en_new,
    )

    if request.is_json or "application/json" in (request.headers.get("Accept") or "").lower():
        return jsonify(
            {
                "status": "success",
                "preferences": {
                    "enable_recommendations": prefs.enable_recommendations,
                    "enable_goal_reminders": prefs.enable_goal_reminders,
                    "enable_new_books": prefs.enable_new_books,
                },
            }
        )

    flash("Notification preferences saved.", "success")
    return redirect(url_for("student.notifications") + "#notificationPreferencesCard")


@student_bp.route("/profile")
@login_required
@student_required
def profile():
    """View institutional student profile, edit permitted fields & change password."""
    student = _current_student()
    profile_form = StudentProfileUpdateForm(
        full_name=current_user.full_name,
        phone_number=student.phone_number or "",
        reading_interests=student.reading_interests or "",
    )
    password_form = StudentPasswordChangeForm()

    return render_template(
        "student/profile.html",
        user=current_user,
        student=student,
        profile_form=profile_form,
        password_form=password_form,
        active_page="profile",
    )


@student_bp.route("/profile/update", methods=["POST"])
@login_required
@student_required
def update_profile():
    """Update permitted personal profile fields (full name and phone number)."""
    student = _current_student()
    profile_form = StudentProfileUpdateForm()
    password_form = StudentPasswordChangeForm()

    if profile_form.validate_on_submit():
        try:
            current_user.full_name = profile_form.full_name.data.strip()
            student.phone_number = (
                profile_form.phone_number.data.strip()
                if profile_form.phone_number.data and profile_form.phone_number.data.strip()
                else None
            )
            student.reading_interests = (
                profile_form.reading_interests.data.strip()
                if profile_form.reading_interests.data and profile_form.reading_interests.data.strip()
                else None
            )
            record_activity(
                action=ActivityLog.ACTION_STUDENT_PROFILE_UPDATED,
                description=f"Student {student.display_student_id} updated personal profile details.",
                user=current_user._get_current_object(),
                related_record_type="student",
                related_record_id=student.id,
                commit=False,
            )
            db.session.commit()
            flash("Your profile details have been updated.", "success")
            return redirect(url_for("student.profile"))
        except SQLAlchemyError:
            db.session.rollback()
            flash("Unable to update profile details. Please try again.", "danger")

    return render_template(
        "student/profile.html",
        user=current_user,
        student=student,
        profile_form=profile_form,
        password_form=password_form,
        active_page="profile",
    )


@student_bp.route("/profile/password", methods=["POST"])
@login_required
@student_required
def change_password():
    """Verify current password and securely update student password hash."""
    student = _current_student()
    profile_form = StudentProfileUpdateForm(
        full_name=current_user.full_name,
        phone_number=student.phone_number or "",
        reading_interests=student.reading_interests or "",
    )
    password_form = StudentPasswordChangeForm()

    if password_form.validate_on_submit():
        if not current_user.check_password(password_form.current_password.data):
            flash("Current password is incorrect.", "danger")
            return render_template(
                "student/profile.html",
                user=current_user,
                student=student,
                profile_form=profile_form,
                password_form=password_form,
                active_page="profile",
            )

        try:
            current_user.set_password(password_form.new_password.data)
            record_activity(
                action=ActivityLog.ACTION_STUDENT_PASSWORD_CHANGED,
                description=f"Student {student.display_student_id} changed account password.",
                user=current_user._get_current_object(),
                related_record_type="user",
                related_record_id=current_user.id,
                commit=False,
            )
            db.session.commit()
            flash("Your password has been updated securely.", "success")
            return redirect(url_for("student.profile"))
        except SQLAlchemyError:
            db.session.rollback()
            flash("Unable to change password right now. Please try again.", "danger")

    return render_template(
        "student/profile.html",
        user=current_user,
        student=student,
        profile_form=profile_form,
        password_form=password_form,
        active_page="profile",
    )
