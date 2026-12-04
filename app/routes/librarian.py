"""
Librarian Portal Routes (Phase 8).

Provides:
- Separate Librarian Portal Login (/librarian/login) enforcing ROLE_LIBRARIAN
- Librarian Operational Dashboard (/librarian/dashboard) with 8 live DB metrics
- Read-only Student Directory & Profile Inspection (/librarian/students, /librarian/students/<id>)
- Personal Operational Activity Logs (/librarian/activity)

Daily Catalog, Circulation & Reporting tools are handled seamlessly in
`books_bp`, `circulation_bp`, and `reports_bp` via `@staff_required`.
"""

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user
from sqlalchemy.orm import joinedload

from app.forms.auth import LoginForm
from app.models.activity_log import ActivityLog
from app.models.student import Student
from app.models.user import User
from app.routes.auth import get_role_dashboard_url
from app.services.audit_service import record_activity
from app.services.circulation_service import get_recent_borrowing_activity
from app.services.librarian_portal_service import (
    get_librarian_dashboard_metrics,
    query_librarian_own_activity,
)
from app.services.student_service import (
    get_student_borrowing_summary,
    get_student_filter_options,
    get_student_summary_counts,
    search_students_paginated,
)
from app.utils.decorators import librarian_required
from app.utils.security import is_safe_redirect_url


librarian_bp = Blueprint("librarian", __name__, url_prefix="/librarian")


@librarian_bp.route("/login", methods=["GET", "POST"])
def login():
    """Dedicated Librarian Portal login enforcing role == LIBRARIAN."""
    if current_user.is_authenticated:
        return redirect(get_role_dashboard_url(current_user.role))

    form = LoginForm()
    if form.validate_on_submit():
        normalized_email = form.email.data.strip().lower()
        user = User.query.filter_by(email=normalized_email).first()

        if user and user.check_password(form.password.data):
            if user.role != User.ROLE_LIBRARIAN:
                record_activity(
                    action=ActivityLog.ACTION_LOGIN_FAILED,
                    description=f"Blocked non-librarian ({user.role}) login attempt on Librarian Portal.",
                    user=user,
                    status=ActivityLog.STATUS_FAILED,
                    related_record_type="user",
                    related_record_id=user.id,
                )
                flash(
                    "This sign-in page is reserved for Librarian staff accounts. "
                    "Please use the appropriate SLMS login page for your role.",
                    "warning",
                )
                return render_template("librarian/login.html", form=form)

            if not user.is_active:
                record_activity(
                    action=ActivityLog.ACTION_LOGIN_FAILED,
                    description="Librarian Portal login blocked: account is deactivated.",
                    user=user,
                    status=ActivityLog.STATUS_FAILED,
                    related_record_type="user",
                    related_record_id=user.id,
                )
                flash("This account has been deactivated. Please contact an administrator.", "danger")
                return render_template("librarian/login.html", form=form)

            login_user(user, remember=form.remember_me.data)
            record_activity(
                action=ActivityLog.ACTION_LOGIN_SUCCESS,
                description="Librarian signed in via Librarian Portal.",
                user=user,
                status=ActivityLog.STATUS_SUCCESS,
                related_record_type="user",
                related_record_id=user.id,
            )
            flash(f"Welcome back, {user.full_name}!", "success")

            next_page = request.args.get("next", "")
            if is_safe_redirect_url(
                next_page,
                host_url=request.host_url,
                allowed_prefixes=("/librarian", "/circulation", "/books"),
            ):
                return redirect(next_page)
            return redirect(url_for("librarian.dashboard"))

        record_activity(
            action=ActivityLog.ACTION_LOGIN_FAILED,
            description=(
                "Librarian Portal failed login: invalid password."
                if user
                else "Librarian Portal failed login: unrecognized email address."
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

    return render_template("librarian/login.html", form=form)


@librarian_bp.route("/dashboard")
@login_required
@librarian_required
def dashboard():
    """Render the Librarian Operational Dashboard with live database statistics."""
    metrics = get_librarian_dashboard_metrics()
    recent_borrowing = get_recent_borrowing_activity(limit=6)
    recent_logs = query_librarian_own_activity(current_user.id, page=1, per_page=5).items

    return render_template(
        "librarian/dashboard.html",
        user=current_user,
        metrics=metrics,
        recent_borrowing=recent_borrowing,
        recent_logs=recent_logs,
        active_page="dashboard",
    )


@librarian_bp.route("/students")
@login_required
@librarian_required
def student_directory():
    """Read-only Student Directory for Librarians (search & view only)."""
    search_query = request.args.get("q", "").strip()
    department = request.args.get("department", "").strip()
    academic_year = request.args.get("academic_year", "").strip()
    status = request.args.get("status", "").strip().lower()
    sort_by = request.args.get("sort", "newest", type=str).strip().lower()
    page = request.args.get("page", 1, type=int) or 1
    per_page = request.args.get("per_page", 10, type=int) or 10
    per_page = max(5, min(per_page, 50))

    counts = get_student_summary_counts()
    filter_options = get_student_filter_options()
    pagination = search_students_paginated(
        search_query=search_query,
        department=department,
        academic_year=academic_year,
        status=status,
        sort_by=sort_by,
        page=max(1, page),
        per_page=per_page,
    )

    return render_template(
        "librarian/students.html",
        user=current_user,
        active_page="students",
        counts=counts,
        filter_options=filter_options,
        students=pagination.items,
        pagination=pagination,
        search_query=search_query,
        selected_department=department,
        selected_year=academic_year,
        selected_status=status,
        selected_sort=sort_by,
        per_page=per_page,
    )


@librarian_bp.route("/students/<int:student_id>")
@login_required
@librarian_required
def view_student(student_id: int):
    """Read-only Student Profile, Borrowing History & Fines for Librarians."""
    student = (
        Student.query.options(joinedload(Student.user))
        .filter_by(id=student_id)
        .first_or_404()
    )
    if not student.user or student.user.role != User.ROLE_STUDENT:
        abort(404)

    borrowing = get_student_borrowing_summary(student)

    return render_template(
        "librarian/student_detail.html",
        user=current_user,
        active_page="students",
        student=student,
        borrowing=borrowing,
    )


@librarian_bp.route("/activity")
@login_required
@librarian_required
def my_activity():
    """View own audited operational activities for the logged-in librarian."""
    search_query = request.args.get("q", "").strip()
    action_filter = request.args.get("action", "").strip().upper()
    page = request.args.get("page", 1, type=int)

    pagination = query_librarian_own_activity(
        user_id=current_user.id,
        search=search_query,
        action_filter=action_filter,
        page=page or 1,
        per_page=15,
    )

    return render_template(
        "librarian/activity.html",
        user=current_user,
        active_page="activity",
        logs=pagination.items,
        pagination=pagination,
        search_query=search_query,
        selected_action=action_filter,
        action_labels=ActivityLog.ACTION_LABELS,
    )


@librarian_bp.route("/announcements", methods=["GET", "POST"])
@login_required
@librarian_required
def announcements():
    """Publish general library announcements to students (Librarian)."""
    from app.routes.admin import render_announcements_page

    return render_announcements_page(
        base_template="librarian/base_librarian.html",
        post_endpoint="librarian.announcements",
    )


@librarian_bp.route("/search")
@login_required
@librarian_required
def global_search_page():
    """Librarian Global Search across books, categories, students, borrowing & reports."""
    from app.services.global_search_service import global_search

    query = request.args.get("q", "", type=str).strip()
    results = global_search(current_user._get_current_object(), query, limit_per_section=6)
    return render_template(
        "staff/global_search.html",
        base_template="librarian/base_librarian.html",
        search_endpoint="librarian.global_search_page",
        user=current_user,
        active_page="global_search",
        results=results,
        query=results["query"],
    )


@librarian_bp.route("/api/global-search")
def api_global_search():
    """JSON Librarian Global Search endpoint (blocks unauthenticated & non-librarian users)."""
    from app.services.global_search_service import global_search

    if not current_user.is_authenticated:
        return jsonify({"status": "error", "message": "Authentication required."}), 401
    if not current_user.is_librarian:
        return jsonify({"status": "error", "message": "Librarian access required."}), 403

    query = request.args.get("q", "", type=str).strip()
    results = global_search(current_user._get_current_object(), query, limit_per_section=5)
    return jsonify({"status": "success", **results}), 200
