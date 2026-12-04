"""
Admin routes — Admin Dashboard views and live database analytics JSON APIs (Phase 3.2).
"""

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import joinedload

from app import db
from app.forms.librarian import (
    AdminAddLibrarianForm,
    AdminEditLibrarianForm,
    AdminResetLibrarianPasswordForm,
)
from app.forms.student import AdminAddStudentForm, AdminEditStudentForm
from app.models.activity_log import ActivityLog
from app.models.librarian import Librarian
from app.models.student import Student
from app.models.user import User
from app.services.admin_intelligence_service import (
    get_admin_intelligence_bundle,
    resolve_admin_date_range,
    save_admin_dashboard_preferences,
)
from app.services.analytics import (
    get_category_distribution,
    get_full_dashboard_payload,
    get_monthly_issuing_trends,
    get_overview_statistics,
    get_recent_activities,
    get_usage_overview,
)
from app.services.audit_service import (
    get_audit_filter_options,
    get_audit_summary_counts,
    record_activity,
    search_activity_logs_paginated,
)
from app.services.librarian_service import (
    get_librarian_activity_summary,
    get_librarian_filter_options,
    get_librarian_summary_counts,
    get_recently_added_librarians,
    search_librarians_paginated,
)
from app.services.student_service import (
    get_student_borrowing_summary,
    get_student_filter_options,
    get_student_summary_counts,
    search_students_paginated,
)
from app.utils.decorators import admin_api_required, admin_required

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


def _parse_months_param(default: int = 6):
    """Validate and return the `months` query parameter (allowed: 6 or 12)."""
    raw = request.args.get("months")
    if raw is None or raw == "":
        return default, None
    try:
        months = int(raw)
    except (TypeError, ValueError):
        return None, "Parameter 'months' must be an integer (6 or 12)."
    if months not in (6, 12):
        return None, "Parameter 'months' must be either 6 or 12."
    return months, None


def _parse_limit_param(default: int = 8, max_limit: int = 25):
    """Validate and return the `limit` query parameter (1..25)."""
    raw = request.args.get("limit")
    if raw is None or raw == "":
        return default, None
    try:
        limit = int(raw)
    except (TypeError, ValueError):
        return None, "Parameter 'limit' must be an integer."
    if limit < 1 or limit > max_limit:
        return None, f"Parameter 'limit' must be between 1 and {max_limit}."
    return limit, None


# ═══════════════════════════════════════════════════════════════════
# HTML Dashboard & Navigation Routes
# ═══════════════════════════════════════════════════════════════════

@admin_bp.route("/dashboard")
@login_required
@admin_required
def dashboard():
    """Render the Admin Dashboard with initial server-side database metrics."""
    overview = get_overview_statistics()
    cards = overview["cards"]
    accounts = overview["accounts"]

    stats = {
        "total_books": cards["total_books"]["titles_count"],
        "book_copies": cards["total_books"]["copies_count"],
        "total_students": cards["total_students"]["total"],
        "active_students": cards["total_students"]["active"],
        "inactive_students": cards["total_students"]["inactive"],
        "books_issued": cards["books_issued"]["active_transactions"],
        "issued_copies": cards["books_issued"]["copies_borrowed"],
        "total_books_issued": cards["books_issued"].get("total_issued", 0),
        "todays_returns": cards["books_issued"].get("todays_returns", 0),
        "overdue_books": cards["overdue_books"]["count"],
        "total_librarians": accounts["total_librarians"],
        "total_admins": accounts["total_admins"],
        "total_users": accounts["total_users"],
    }
    recent_activities = get_recent_activities(limit=8)

    from app.services.circulation_service import get_recent_borrowing_activity

    recent_borrowing = get_recent_borrowing_activity(limit=6)

    preset_arg = request.args.get("preset", "").strip().lower() or None
    date_from_arg = request.args.get("date_from", "").strip()
    date_to_arg = request.args.get("date_to", "").strip()
    audit_page = request.args.get("audit_page", 1, type=int) or 1

    intel = get_admin_intelligence_bundle(
        admin_user=current_user._get_current_object(),
        preset=preset_arg,
        date_from_raw=date_from_arg,
        date_to_raw=date_to_arg,
        activity_page=audit_page,
    )
    if (preset_arg or date_from_arg or date_to_arg) and not intel["date_filter"]["valid"]:
        flash(intel["date_filter"]["error"], "warning")

    return render_template(
        "admin/dashboard.html",
        user=current_user,
        stats=stats,
        recent_activities=recent_activities,
        recent_borrowing=recent_borrowing,
        intel=intel,
        active_page="dashboard",
    )


@admin_bp.route("/staff")
@login_required
@admin_required
def manage_staff():
    """Librarian Management Dashboard with search, filters, sorting, and pagination."""
    search_query = request.args.get("q", "").strip()
    department = request.args.get("department", "").strip()
    status = request.args.get("status", "").strip().lower()
    sort_by = request.args.get("sort", "newest").strip().lower()
    if sort_by not in ("newest", "oldest", "name_asc", "name_desc", "staff_id"):
        sort_by = "newest"
    page = request.args.get("page", 1, type=int) or 1
    if page < 1:
        page = 1
    per_page = request.args.get("per_page", 10, type=int) or 10
    per_page = max(5, min(per_page, 50))

    counts = get_librarian_summary_counts()
    recent_librarians = get_recently_added_librarians(limit=3)
    filter_options = get_librarian_filter_options()
    pagination = search_librarians_paginated(
        search_query=search_query,
        department=department,
        status=status,
        sort_by=sort_by,
        page=page,
        per_page=per_page,
    )

    return render_template(
        "admin/librarians/index.html",
        user=current_user,
        active_page="librarians",
        counts=counts,
        recent_librarians=recent_librarians,
        filter_options=filter_options,
        pagination=pagination,
        librarians=pagination.items,
        search_query=search_query,
        selected_department=department,
        selected_status=status,
        selected_sort=sort_by,
        per_page=per_page,
    )


@admin_bp.route("/staff/add", methods=["GET", "POST"])
@login_required
@admin_required
def add_librarian():
    """Create a new librarian staff account (ADMIN only; LIBRARIAN role enforced)."""
    form = AdminAddLibrarianForm()

    if form.validate_on_submit():
        try:
            librarian_user = User(
                full_name=form.full_name.data.strip(),
                email=form.email.data.strip().lower(),
                role=User.ROLE_LIBRARIAN,
                is_active=True,
            )
            librarian_user.set_password(form.password.data)
            db.session.add(librarian_user)
            db.session.flush()

            lib_profile = Librarian(
                user_id=librarian_user.id,
                staff_id=form.staff_id.data.strip().upper(),
                department=form.department.data.strip(),
                phone_number=form.phone_number.data.strip() if form.phone_number.data else None,
            )
            db.session.add(lib_profile)
            record_activity(
                action=ActivityLog.ACTION_LIBRARIAN_CREATED,
                description=f"Created librarian '{librarian_user.full_name}' ({lib_profile.display_staff_id}, Dept: {lib_profile.department}).",
                user=current_user._get_current_object(),
                related_record_type="librarian",
                related_record_id=librarian_user.id,
                commit=False,
            )
            db.session.commit()

            flash(
                f"Librarian '{librarian_user.full_name}' ({lib_profile.display_staff_id}) created successfully.",
                "success",
            )
            return redirect(url_for("admin.manage_staff"))
        except IntegrityError:
            db.session.rollback()
            flash("A staff account with the same Email or Staff ID already exists.", "danger")
        except SQLAlchemyError as exc:
            db.session.rollback()
            current_app.logger.error("Error adding librarian: %s", type(exc).__name__)
            flash("An error occurred while creating the librarian account. Please try again.", "danger")

    return render_template(
        "admin/librarians/add.html",
        user=current_user,
        active_page="librarians",
        form=form,
    )


@admin_bp.route("/staff/<int:user_id>")
@login_required
@admin_required
def view_librarian(user_id: int):
    """Display detailed librarian profile and operational activity status."""
    librarian_user = (
        User.query.options(joinedload(User.librarian))
        .filter_by(id=user_id, role=User.ROLE_LIBRARIAN)
        .first_or_404()
    )
    activity = get_librarian_activity_summary(librarian_user)

    return render_template(
        "admin/librarians/profile.html",
        user=current_user,
        active_page="librarians",
        librarian_user=librarian_user,
        activity=activity,
    )


@admin_bp.route("/staff/<int:user_id>/edit", methods=["GET", "POST"])
@login_required
@admin_required
def edit_librarian(user_id: int):
    """Update librarian profile fields without modifying password."""
    librarian_user = (
        User.query.options(joinedload(User.librarian))
        .filter_by(id=user_id, role=User.ROLE_LIBRARIAN)
        .first_or_404()
    )
    existing_profile = librarian_user.librarian

    form = AdminEditLibrarianForm(
        original_user_id=librarian_user.id,
        original_librarian_pk=existing_profile.id if existing_profile else None,
    )

    if request.method == "GET":
        form.full_name.data = librarian_user.full_name
        form.email.data = librarian_user.email
        form.staff_id.data = (
            existing_profile.display_staff_id
            if existing_profile
            else f"LIB-{librarian_user.id:04d}"
        )
        form.phone_number.data = existing_profile.phone_number if existing_profile else None
        form.department.data = (
            existing_profile.department if existing_profile else "General Library"
        )

    if form.validate_on_submit():
        try:
            librarian_user.full_name = form.full_name.data.strip()
            librarian_user.email = form.email.data.strip().lower()

            if existing_profile is None:
                existing_profile = Librarian(user_id=librarian_user.id)
                db.session.add(existing_profile)

            existing_profile.staff_id = form.staff_id.data.strip().upper()
            existing_profile.department = form.department.data.strip()
            existing_profile.phone_number = (
                form.phone_number.data.strip() if form.phone_number.data else None
            )

            record_activity(
                action=ActivityLog.ACTION_LIBRARIAN_UPDATED,
                description=f"Updated librarian profile for '{librarian_user.full_name}' ({existing_profile.display_staff_id}).",
                user=current_user._get_current_object(),
                related_record_type="librarian",
                related_record_id=librarian_user.id,
                commit=False,
            )
            db.session.commit()
            flash(f"Librarian '{librarian_user.full_name}' updated successfully.", "success")
            return redirect(url_for("admin.view_librarian", user_id=librarian_user.id))
        except IntegrityError:
            db.session.rollback()
            flash("Update failed: Email or Staff ID is already in use.", "danger")
        except SQLAlchemyError as exc:
            db.session.rollback()
            current_app.logger.error("Error updating librarian %s: %s", user_id, type(exc).__name__)
            flash("An error occurred while updating librarian details.", "danger")

    return render_template(
        "admin/librarians/edit.html",
        user=current_user,
        active_page="librarians",
        librarian_user=librarian_user,
        form=form,
    )


@admin_bp.route("/staff/<int:user_id>/reset-password", methods=["GET", "POST"])
@login_required
@admin_required
def reset_librarian_password(user_id: int):
    """Separate secure endpoint for administrator-initiated librarian password reset."""
    librarian_user = (
        User.query.options(joinedload(User.librarian))
        .filter_by(id=user_id, role=User.ROLE_LIBRARIAN)
        .first_or_404()
    )
    form = AdminResetLibrarianPasswordForm()

    if form.validate_on_submit():
        try:
            librarian_user.set_password(form.new_password.data)
            record_activity(
                action=ActivityLog.ACTION_LIBRARIAN_PASSWORD_RESET,
                description=f"Reset password for librarian '{librarian_user.full_name}'.",
                user=current_user._get_current_object(),
                related_record_type="librarian",
                related_record_id=librarian_user.id,
                commit=False,
            )
            db.session.commit()
            flash(
                f"Password for librarian '{librarian_user.full_name}' has been reset successfully.",
                "success",
            )
            return redirect(url_for("admin.view_librarian", user_id=librarian_user.id))
        except SQLAlchemyError as exc:
            db.session.rollback()
            current_app.logger.error("Error resetting librarian password %s: %s", user_id, type(exc).__name__)
            flash("Unable to reset password right now. Please try again.", "danger")

    return render_template(
        "admin/librarians/reset_password.html",
        user=current_user,
        active_page="librarians",
        librarian_user=librarian_user,
        form=form,
    )


@admin_bp.route("/staff/<int:user_id>/toggle-status", methods=["POST"])
@login_required
@admin_required
def toggle_librarian_status(user_id: int):
    """Activate or deactivate a librarian account without deleting records."""
    librarian_user = User.query.filter_by(id=user_id, role=User.ROLE_LIBRARIAN).first_or_404()

    # Safeguard: prevent self-deactivation
    if librarian_user.id == current_user.id:
        flash("You cannot deactivate your own account.", "danger")
        return redirect(url_for("admin.manage_staff"))

    try:
        librarian_user.is_active = not librarian_user.is_active
        state_label = "activated" if librarian_user.is_active else "deactivated"
        record_activity(
            action=(
                ActivityLog.ACTION_LIBRARIAN_ACTIVATED
                if librarian_user.is_active
                else ActivityLog.ACTION_LIBRARIAN_DEACTIVATED
            ),
            description=f"{state_label.capitalize()} librarian account for '{librarian_user.full_name}'.",
            user=current_user._get_current_object(),
            related_record_type="librarian",
            related_record_id=librarian_user.id,
            commit=False,
        )
        db.session.commit()
        flash(
            f"Librarian account for '{librarian_user.full_name}' has been {state_label}.",
            "success" if librarian_user.is_active else "warning",
        )
    except SQLAlchemyError as exc:
        db.session.rollback()
        current_app.logger.error("Error toggling librarian status %s: %s", user_id, type(exc).__name__)
        flash("Unable to update librarian account status. Please try again.", "danger")

    next_url = request.form.get("next", "").strip()
    if next_url and next_url.startswith("/admin/staff"):
        return redirect(next_url)
    return redirect(url_for("admin.manage_staff"))


@admin_bp.route("/students")
@login_required
@admin_required
def manage_students():
    """Student Management Dashboard with search, filters, and pagination."""
    search_query = request.args.get("q", "").strip()
    department = request.args.get("department", "").strip()
    academic_year = request.args.get("academic_year", "").strip()
    status = request.args.get("status", "").strip().lower()
    sort_by = request.args.get("sort", "newest").strip().lower()
    page = request.args.get("page", 1, type=int) or 1
    if page < 1:
        page = 1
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
        page=page,
        per_page=per_page,
    )

    return render_template(
        "admin/students/index.html",
        user=current_user,
        active_page="students",
        counts=counts,
        filter_options=filter_options,
        pagination=pagination,
        students=pagination.items,
        search_query=search_query,
        selected_department=department,
        selected_year=academic_year,
        selected_status=status,
        selected_sort=sort_by,
        per_page=per_page,
    )


@admin_bp.route("/students/add", methods=["GET", "POST"])
@login_required
@admin_required
def add_student():
    """Create a new student account and profile (ADMIN only)."""
    form = AdminAddStudentForm()

    if form.validate_on_submit():
        try:
            user = User(
                full_name=form.full_name.data.strip(),
                email=form.email.data.strip().lower(),
                role=User.ROLE_STUDENT,
                is_active=True,
            )
            user.set_password(form.password.data)
            db.session.add(user)
            db.session.flush()

            student = Student(
                user_id=user.id,
                student_id=form.student_id.data.strip().upper(),
                roll_number=form.roll_number.data.strip().upper(),
                department=form.department.data.strip(),
                academic_year=form.academic_year.data.strip(),
                phone_number=form.phone_number.data.strip() if form.phone_number.data else None,
            )
            db.session.add(student)
            db.session.flush()
            record_activity(
                action=ActivityLog.ACTION_STUDENT_CREATED,
                description=f"Created student '{user.full_name}' ({student.display_student_id}, Roll: {student.roll_number}).",
                user=current_user._get_current_object(),
                related_record_type="student",
                related_record_id=student.id,
                commit=False,
            )
            db.session.commit()

            flash(
                f"Student '{user.full_name}' ({student.display_student_id}) has been created successfully.",
                "success",
            )
            return redirect(url_for("admin.manage_students"))
        except IntegrityError:
            db.session.rollback()
            flash("A student with the same Email, Student ID, or Roll Number already exists.", "danger")
        except SQLAlchemyError as exc:
            db.session.rollback()
            current_app.logger.error("Error adding student: %s", type(exc).__name__)
            flash("An error occurred while creating the student account. Please try again.", "danger")

    return render_template(
        "admin/students/add.html",
        user=current_user,
        active_page="students",
        form=form,
    )


@admin_bp.route("/students/<int:student_id>")
@login_required
@admin_required
def view_student(student_id: int):
    """Display detailed student profile and borrowing summary."""
    student = (
        Student.query.options(joinedload(Student.user))
        .filter_by(id=student_id)
        .first_or_404()
    )
    if not student.user or student.user.role != User.ROLE_STUDENT:
        abort(404)

    borrowing = get_student_borrowing_summary(student)

    return render_template(
        "admin/students/profile.html",
        user=current_user,
        active_page="students",
        student=student,
        borrowing=borrowing,
    )


@admin_bp.route("/students/<int:student_id>/edit", methods=["GET", "POST"])
@login_required
@admin_required
def edit_student(student_id: int):
    """Update an existing student's user and academic details."""
    student = (
        Student.query.options(joinedload(Student.user))
        .filter_by(id=student_id)
        .first_or_404()
    )
    if not student.user or student.user.role != User.ROLE_STUDENT:
        abort(404)

    form = AdminEditStudentForm(
        original_user_id=student.user.id,
        original_student_pk=student.id,
    )

    if request.method == "GET":
        form.full_name.data = student.user.full_name
        form.email.data = student.user.email
        form.student_id.data = student.display_student_id
        form.roll_number.data = student.roll_number
        form.department.data = student.department
        form.academic_year.data = student.academic_year
        form.phone_number.data = student.phone_number

    if form.validate_on_submit():
        try:
            student.user.full_name = form.full_name.data.strip()
            student.user.email = form.email.data.strip().lower()
            if form.student_id.data and form.student_id.data.strip():
                student.student_id = form.student_id.data.strip().upper()
            student.roll_number = form.roll_number.data.strip().upper()
            student.department = form.department.data.strip()
            student.academic_year = form.academic_year.data.strip()
            student.phone_number = (
                form.phone_number.data.strip() if form.phone_number.data else None
            )

            record_activity(
                action=ActivityLog.ACTION_STUDENT_UPDATED,
                description=f"Updated student details for '{student.user.full_name}' ({student.display_student_id}).",
                user=current_user._get_current_object(),
                related_record_type="student",
                related_record_id=student.id,
                commit=False,
            )
            db.session.commit()
            flash(f"Student '{student.user.full_name}' updated successfully.", "success")
            return redirect(url_for("admin.view_student", student_id=student.id))
        except IntegrityError:
            db.session.rollback()
            flash("Update failed: Email, Student ID, or Roll Number is already in use.", "danger")
        except SQLAlchemyError as exc:
            db.session.rollback()
            current_app.logger.error("Error updating student %s: %s", student_id, type(exc).__name__)
            flash("An error occurred while updating student details.", "danger")

    return render_template(
        "admin/students/edit.html",
        user=current_user,
        active_page="students",
        student=student,
        form=form,
    )


@admin_bp.route("/students/<int:student_id>/toggle-status", methods=["POST"])
@login_required
@admin_required
def toggle_student_status(student_id: int):
    """Activate or deactivate a student account without deleting records."""
    student = (
        Student.query.options(joinedload(Student.user))
        .filter_by(id=student_id)
        .first_or_404()
    )
    if not student.user or student.user.role != User.ROLE_STUDENT:
        abort(404)

    # Safeguard: prevent admin self-deactivation
    if student.user.id == current_user.id:
        flash("You cannot deactivate your own administrator account.", "danger")
        return redirect(url_for("admin.manage_students"))

    try:
        student.user.is_active = not student.user.is_active
        state_label = "activated" if student.user.is_active else "deactivated"
        record_activity(
            action=(
                ActivityLog.ACTION_STUDENT_ACTIVATED
                if student.user.is_active
                else ActivityLog.ACTION_STUDENT_DEACTIVATED
            ),
            description=f"{state_label.capitalize()} student account for '{student.user.full_name}' ({student.display_student_id}).",
            user=current_user._get_current_object(),
            related_record_type="student",
            related_record_id=student.id,
            commit=False,
        )
        db.session.commit()
        flash(
            f"Student account for '{student.user.full_name}' has been {state_label}.",
            "success" if student.user.is_active else "warning",
        )
    except SQLAlchemyError as exc:
        db.session.rollback()
        current_app.logger.error("Error toggling student status %s: %s", student_id, type(exc).__name__)
        flash("Unable to update student account status. Please try again.", "danger")

    next_url = request.form.get("next", "").strip()
    if next_url and next_url.startswith("/admin/students"):
        return redirect(next_url)
    return redirect(url_for("admin.manage_students"))


@admin_bp.route("/books")
@login_required
@admin_required
def manage_books():
    """Live Book Management Dashboard & Catalog (Phase 4)."""
    from app.routes.books import render_books_dashboard

    return render_books_dashboard()


@admin_bp.route("/categories", methods=["GET", "POST"])
@login_required
@admin_required
def manage_categories():
    """Live Book Categories Management Page (Phase 4)."""
    from app.routes.books import render_categories_page

    return render_categories_page(redirect_endpoint="admin.manage_categories")


@admin_bp.route("/issue-return")
@login_required
@admin_required
def issue_return():
    """Live Issue & Return / Borrowing Records Hub (Phase 5)."""
    from app.routes.circulation import render_borrowing_records_page

    return render_borrowing_records_page(active_page="issue_return")


@admin_bp.route("/reports")
@login_required
@admin_required
def reports():
    """Live Reports & Analytics Dashboard (Phase 6)."""
    from app.routes.reports import render_reports_dashboard

    return render_reports_dashboard(active_page="reports")


@admin_bp.route("/settings", methods=["GET", "POST"])
@login_required
@admin_required
def settings():
    """System & Library Borrowing Rules Settings Page (Phase 5)."""
    from app.forms.circulation import LibraryRuleForm
    from app.models.library_rule import LibraryRule

    rules = LibraryRule.get_active_rules()
    form = LibraryRuleForm(obj=rules)

    if form.validate_on_submit():
        rules.max_books_per_student = int(form.max_books_per_student.data)
        rules.default_borrow_days = int(form.default_borrow_days.data)
        rules.fine_per_day = form.fine_per_day.data
        rules.updated_by_user_id = current_user.id
        try:
            record_activity(
                action=ActivityLog.ACTION_BORROWING_RULE_UPDATED,
                description=(
                    f"Updated library rules: max {rules.max_books_per_student} book(s)/student, "
                    f"{rules.default_borrow_days}-day duration, fine {rules.fine_rate_decimal:.2f}/day."
                ),
                user=current_user._get_current_object(),
                related_record_type="LibraryRule",
                related_record_id=rules.id,
                commit=False,
            )
            db.session.commit()
            flash("Library borrowing rules and fine settings updated successfully.", "success")
            return redirect(url_for("admin.settings"))
        except SQLAlchemyError:
            db.session.rollback()
            flash("Unable to update library settings. Please try again.", "danger")

    return render_template(
        "admin/settings.html",
        user=current_user,
        active_page="settings",
        form=form,
        rules=rules,
    )


def render_announcements_page(base_template: str = "admin/base_admin.html", post_endpoint: str = "admin.announcements"):
    """Shared staff announcement manager for Admin and Librarian roles."""
    from app.forms.notification import AnnouncementForm
    from app.models.notification import LibraryAnnouncement
    from app.services.notification_service import (
        get_announcement_audience_choices,
        publish_library_announcement,
    )

    form = AnnouncementForm()
    form.target_audience.choices = get_announcement_audience_choices()

    if form.validate_on_submit():
        try:
            ann = publish_library_announcement(
                sender=current_user._get_current_object(),
                title=form.title.data,
                message=form.message.data,
                target_audience=form.target_audience.data,
            )
            flash(
                f"Announcement '{ann.title}' published to {ann.recipients_count} student(s).",
                "success",
            )
            return redirect(url_for(post_endpoint))
        except (ValueError, PermissionError) as exc:
            flash(str(exc), "warning")
        except SQLAlchemyError:
            db.session.rollback()
            flash("Unable to publish announcement right now. Please try again.", "danger")

    announcements = (
        LibraryAnnouncement.query.order_by(LibraryAnnouncement.created_at.desc(), LibraryAnnouncement.id.desc())
        .limit(20)
        .all()
    )
    return render_template(
        "staff/announcements.html",
        base_template=base_template,
        post_endpoint=post_endpoint,
        user=current_user,
        active_page="announcements",
        form=form,
        announcements=announcements,
    )


@admin_bp.route("/announcements", methods=["GET", "POST"])
@login_required
@admin_required
def announcements():
    """Publish general library announcements to students (Admin)."""
    return render_announcements_page(base_template="admin/base_admin.html", post_endpoint="admin.announcements")


# ═══════════════════════════════════════════════════════════════════
# Phase 12: Backup, Recovery & Data Management (ADMIN Only)
# ═══════════════════════════════════════════════════════════════════

@admin_bp.route("/backups")
@login_required
@admin_required
def backups():
    """Admin Backup, Recovery & Data Management dashboard."""
    from app.services.backup_service import get_data_management_overview

    overview = get_data_management_overview()
    return render_template(
        "admin/backups.html",
        user=current_user,
        active_page="backups",
        overview=overview,
    )


@admin_bp.route("/backups/create", methods=["POST"])
@login_required
@admin_required
def create_backup():
    """Create a manual verified database backup archive."""
    from app.models.data_management import BackupRecord
    from app.services.backup_service import BackupError, create_database_backup

    notes = request.form.get("notes", "").strip() or None
    try:
        rec = create_database_backup(
            actor_user=current_user._get_current_object(),
            backup_type=BackupRecord.TYPE_MANUAL,
            notes=notes,
        )
        flash(
            f"Backup '{rec.filename}' completed successfully ({rec.total_records} records, {rec.size_label}).",
            "success",
        )
    except BackupError as exc:
        flash(str(exc), "danger")
    return redirect(url_for("admin.backups"))


@admin_bp.route("/backups/download/<filename>")
@login_required
@admin_required
def download_backup(filename: str):
    """Download a verified backup archive after strict path traversal checks."""
    from app.models.data_management import BackupRecord
    from app.services.backup_service import BackupError, resolve_safe_backup_path

    try:
        safe_path = resolve_safe_backup_path(filename)
    except BackupError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("admin.backups"))

    rec = BackupRecord.query.filter_by(filename=filename, status=BackupRecord.STATUS_SUCCESS).first()
    if not rec:
        abort(404)

    import os

    if not os.path.isfile(safe_path):
        abort(404)

    return send_file(
        safe_path,
        as_attachment=True,
        download_name=rec.filename,
        mimetype="application/zip",
    )


@admin_bp.route("/backups/schedule", methods=["POST"])
@login_required
@admin_required
def save_backup_schedule():
    """Update automatic scheduled backup frequency, status & retention policy."""
    from app.services.backup_service import (
        BackupError,
        run_scheduled_backup_if_due,
        update_backup_schedule_settings,
    )

    is_enabled = request.form.get("is_enabled") in ("on", "1", "true", "True", "y")
    frequency = request.form.get("frequency", "DAILY").strip().upper()
    retention = request.form.get("retention_count", "7").strip()
    run_now = request.form.get("run_now") == "1"

    try:
        settings = update_backup_schedule_settings(
            admin_user=current_user._get_current_object(),
            is_enabled=is_enabled,
            frequency=frequency,
            retention_count=int(retention),
        )
        if run_now:
            res = run_scheduled_backup_if_due(force=True)
            if res.get("error"):
                flash(f"Schedule saved, but test run failed: {res['error']}", "warning")
            else:
                rec = res["record"]
                flash(
                    f"Schedule saved ({settings.frequency}) and scheduled backup '{rec.filename}' completed.",
                    "success",
                )
        else:
            flash(
                f"Backup schedule saved ({'Enabled' if settings.is_enabled else 'Disabled'} — {settings.frequency}, keep {settings.retention_count}).",
                "success",
            )
    except (BackupError, ValueError) as exc:
        flash(str(exc), "danger")

    return redirect(url_for("admin.backups"))


@admin_bp.route("/backups/restore", methods=["POST"])
@login_required
@admin_required
def restore_backup():
    """Controlled database restoration requiring explicit confirmation and safety backup."""
    from app.services.backup_service import (
        BackupError,
        resolve_safe_backup_path,
        restore_database_from_archive,
    )

    confirm_text = request.form.get("confirm_text", "").strip().upper()
    confirm_box = request.form.get("confirm_checkbox") in ("on", "1", "true", "True", "y")
    confirm_explicit = (confirm_text == "RESTORE") and confirm_box

    uploaded = request.files.get("backup_file")
    existing_filename = request.form.get("existing_filename", "").strip()

    raw_bytes = b""
    source_label = "archive"
    try:
        if uploaded and getattr(uploaded, "filename", ""):
            source_label = uploaded.filename.strip()
            raw_bytes = uploaded.read()
        elif existing_filename:
            safe_path = resolve_safe_backup_path(existing_filename)
            import os

            if not os.path.isfile(safe_path):
                raise BackupError("Selected saved backup file was not found.")
            source_label = existing_filename
            with open(safe_path, "rb") as fh:
                raw_bytes = fh.read()
        else:
            raise BackupError("Please upload a `.zip` backup file or select an existing saved backup.")

        result = restore_database_from_archive(
            raw_bytes=raw_bytes,
            admin_user=current_user._get_current_object(),
            confirm_explicit=confirm_explicit,
            source_label=source_label,
        )
        flash(
            f"Database restored successfully from '{source_label}' "
            f"({result['total_restored']} rows restored). "
            f"Safety backup created: '{result['safety_backup'].filename}'.",
            "success",
        )
    except (BackupError, PermissionError, OSError) as exc:
        flash(str(exc), "danger")

    return redirect(url_for("admin.backups"))


@admin_bp.route("/data-management/export/<dataset>")
@login_required
@admin_required
def export_data_csv(dataset: str):
    """Stream authorized Admin CSV exports without sensitive password hashes."""
    from app.services.backup_service import BackupError, generate_csv_export

    try:
        buf, filename, _count = generate_csv_export(dataset, current_user._get_current_object())
        return send_file(
            buf,
            as_attachment=True,
            download_name=filename,
            mimetype="text/csv; charset=utf-8",
        )
    except BackupError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("admin.backups"))


# ═══════════════════════════════════════════════════════════════════
# Activity Logs & Audit System (Read-Only, ADMIN Only)
# ═══════════════════════════════════════════════════════════════════

@admin_bp.route("/logs")
@login_required
@admin_required
def activity_logs():
    """Activity Logs Dashboard with summary cards, search, filters, and pagination."""
    search_query = request.args.get("q", "").strip()
    role = request.args.get("role", "").strip().upper()
    action_type = request.args.get("action", "").strip().upper()
    date_from = request.args.get("date_from", "").strip()
    date_to = request.args.get("date_to", "").strip()
    status = request.args.get("status", "").strip().upper()
    sort_by = request.args.get("sort", "newest").strip().lower()
    page = request.args.get("page", 1, type=int) or 1
    if page < 1:
        page = 1
    per_page = request.args.get("per_page", 15, type=int) or 15
    per_page = max(5, min(per_page, 50))

    counts = get_audit_summary_counts()
    filter_options = get_audit_filter_options()
    pagination, date_error = search_activity_logs_paginated(
        search_query=search_query,
        role=role,
        action_type=action_type,
        date_from=date_from,
        date_to=date_to,
        status=status,
        sort_by=sort_by,
        page=page,
        per_page=per_page,
    )

    if date_error:
        flash(date_error, "warning")

    return render_template(
        "admin/logs/index.html",
        user=current_user,
        active_page="activity_logs",
        counts=counts,
        filter_options=filter_options,
        pagination=pagination,
        logs=pagination.items,
        search_query=search_query,
        selected_role=role,
        selected_action=action_type,
        selected_date_from=date_from,
        selected_date_to=date_to,
        selected_status=status,
        selected_sort=sort_by,
        per_page=per_page,
    )


@admin_bp.route("/logs/<int:log_id>")
@login_required
@admin_required
def view_activity_log(log_id: int):
    """Display immutable details for a single audit log record."""
    log_entry = (
        ActivityLog.query.options(joinedload(ActivityLog.user))
        .filter_by(id=log_id)
        .first_or_404()
    )

    related_url = None
    if log_entry.related_record_type == "student" and log_entry.related_record_id:
        if db.session.get(Student, log_entry.related_record_id):
            related_url = url_for("admin.view_student", student_id=log_entry.related_record_id)
    elif log_entry.related_record_type == "librarian" and log_entry.related_record_id:
        if User.query.filter_by(id=log_entry.related_record_id, role=User.ROLE_LIBRARIAN).first():
            related_url = url_for("admin.view_librarian", user_id=log_entry.related_record_id)

    return render_template(
        "admin/logs/detail.html",
        user=current_user,
        active_page="activity_logs",
        log_entry=log_entry,
        related_url=related_url,
    )


# ═══════════════════════════════════════════════════════════════════
# Admin Analytics JSON API Endpoints (ADMIN Role Protected)
# ═══════════════════════════════════════════════════════════════════

@admin_bp.route("/api/dashboard")
@admin_api_required
def api_dashboard():
    """Return full bundled dashboard statistics, analytics, and recent activity."""
    months, err = _parse_months_param(default=6)
    if err:
        return jsonify({"status": "error", "message": err}), 400

    limit, err = _parse_limit_param(default=8)
    if err:
        return jsonify({"status": "error", "message": err}), 400

    try:
        payload = get_full_dashboard_payload(months=months, activity_limit=limit)
        return jsonify(payload), 200
    except SQLAlchemyError as exc:
        db.session.rollback()
        current_app.logger.error("Admin dashboard API DB error: %s", type(exc).__name__)
        return jsonify({"status": "error", "message": "Unable to load dashboard analytics."}), 500


@admin_bp.route("/api/stats")
@admin_api_required
def api_stats():
    """Return the 4 overview card statistics and account breakdown."""
    try:
        overview = get_overview_statistics()
        return jsonify({"status": "success", **overview}), 200
    except SQLAlchemyError as exc:
        db.session.rollback()
        current_app.logger.error("Admin stats API DB error: %s", type(exc).__name__)
        return jsonify({"status": "error", "message": "Unable to retrieve statistics."}), 500


@admin_bp.route("/api/analytics/issuing-trends")
@admin_api_required
def api_issuing_trends():
    """Return monthly book issuing trend data for the last 6 or 12 months."""
    months, err = _parse_months_param(default=6)
    if err:
        return jsonify({"status": "error", "message": err}), 400

    try:
        trends = get_monthly_issuing_trends(months=months)
        return jsonify({"status": "success", **trends}), 200
    except SQLAlchemyError as exc:
        db.session.rollback()
        current_app.logger.error("Issuing trends API DB error: %s", type(exc).__name__)
        return jsonify({"status": "error", "message": "Unable to retrieve issuing trends."}), 500


@admin_bp.route("/api/analytics/category-distribution")
@admin_api_required
def api_category_distribution():
    """Return book count and percentage distribution across categories."""
    try:
        distribution = get_category_distribution()
        return jsonify({"status": "success", **distribution}), 200
    except SQLAlchemyError as exc:
        db.session.rollback()
        current_app.logger.error("Category distribution API DB error: %s", type(exc).__name__)
        return jsonify({"status": "error", "message": "Unable to retrieve category distribution."}), 500


@admin_bp.route("/api/analytics/usage-overview")
@admin_api_required
def api_usage_overview():
    """Return circulation summary and student department distribution."""
    try:
        usage = get_usage_overview()
        return jsonify({"status": "success", **usage}), 200
    except SQLAlchemyError as exc:
        db.session.rollback()
        current_app.logger.error("Usage overview API DB error: %s", type(exc).__name__)
        return jsonify({"status": "error", "message": "Unable to retrieve usage overview."}), 500


@admin_bp.route("/api/recent-activity")
@admin_api_required
def api_recent_activity():
    """Return real database-backed recent activity events."""
    limit, err = _parse_limit_param(default=8)
    if err:
        return jsonify({"status": "error", "message": err}), 400

    try:
        activities = get_recent_activities(limit=limit)
        return jsonify({"status": "success", "activities": activities}), 200
    except SQLAlchemyError as exc:
        db.session.rollback()
        current_app.logger.error("Recent activity API DB error: %s", type(exc).__name__)
        return jsonify({"status": "error", "message": "Unable to retrieve recent activity."}), 500


@admin_bp.route("/api/intelligence")
@admin_api_required
def api_intelligence():
    """Return Phase 10 date-filtered analytics, system KPIs, insights, health & paginated logs."""
    preset = request.args.get("preset", "").strip().lower() or None
    date_from_raw = request.args.get("date_from", "").strip()
    date_to_raw = request.args.get("date_to", "").strip()
    activity_page = request.args.get("activity_page", 1, type=int) or 1

    if preset or date_from_raw or date_to_raw:
        check = resolve_admin_date_range(
            preset=preset or "custom",
            date_from_raw=date_from_raw,
            date_to_raw=date_to_raw,
        )
        if not check["valid"]:
            return jsonify({"status": "error", "message": check["error"]}), 400

    try:
        bundle = get_admin_intelligence_bundle(
            admin_user=current_user._get_current_object(),
            preset=preset,
            date_from_raw=date_from_raw,
            date_to_raw=date_to_raw,
            activity_page=max(1, activity_page),
        )
        return jsonify({"status": "success", **bundle}), 200
    except SQLAlchemyError as exc:
        db.session.rollback()
        current_app.logger.error("Admin intelligence API DB error: %s", type(exc).__name__)
        return jsonify({"status": "error", "message": "Unable to compute system intelligence."}), 500


@admin_bp.route("/api/dashboard-preferences", methods=["POST"])
@admin_api_required
def api_save_dashboard_preferences():
    """Persist Admin dashboard widget order, visibility, and default analytics preset."""
    payload = request.get_json(silent=True) or {}
    if not isinstance(payload, dict):
        return jsonify({"status": "error", "message": "Invalid JSON payload."}), 400

    default_preset = str(payload.get("default_date_preset", "6m")).strip().lower()
    widget_order = payload.get("widget_order", [])
    hidden_widgets = payload.get("hidden_widgets", [])

    if not isinstance(widget_order, list) or not isinstance(hidden_widgets, list):
        return jsonify({"status": "error", "message": "Widget order and hidden lists must be arrays."}), 400

    try:
        pref = save_admin_dashboard_preferences(
            user_id=current_user.id,
            default_date_preset=default_preset,
            widget_order=widget_order,
            hidden_widgets=hidden_widgets,
        )
        return jsonify({"status": "success", "preferences": pref.to_dict()}), 200
    except ValueError as exc:
        return jsonify({"status": "error", "message": str(exc)}), 400
    except SQLAlchemyError as exc:
        db.session.rollback()
        current_app.logger.error("Dashboard preference save DB error: %s", type(exc).__name__)
        return jsonify({"status": "error", "message": "Unable to save dashboard preferences."}), 500


# ═══════════════════════════════════════════════════════════════════
# Phase 13: Admin Role-Aware Global Search
# ═══════════════════════════════════════════════════════════════════

@admin_bp.route("/search")
@login_required
@admin_required
def global_search_page():
    """Admin Global Search across books, categories, students, librarians, borrowing, logs & reports."""
    from app.services.global_search_service import global_search

    query = request.args.get("q", "", type=str).strip()
    results = global_search(current_user._get_current_object(), query, limit_per_section=6)
    return render_template(
        "staff/global_search.html",
        base_template="admin/base_admin.html",
        search_endpoint="admin.global_search_page",
        user=current_user,
        active_page="global_search",
        results=results,
        query=results["query"],
    )


@admin_bp.route("/api/global-search")
@admin_api_required
def api_global_search():
    """JSON Admin Global Search endpoint respecting ADMIN permissions."""
    from app.services.global_search_service import global_search

    query = request.args.get("q", "", type=str).strip()
    results = global_search(current_user._get_current_object(), query, limit_per_section=5)
    return jsonify({"status": "success", **results}), 200
