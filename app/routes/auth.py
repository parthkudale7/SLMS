"""
Authentication routes for SLMS — Login, Student Registration, Logout.
Includes automatic server-side ActivityLog audit recording (Phase 3.5).
"""

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app import db
from app.forms.auth import LoginForm, StudentRegisterForm
from app.models.activity_log import ActivityLog
from app.models.student import Student
from app.models.user import User
from app.services.audit_service import record_activity
from app.utils.security import is_safe_redirect_url

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


def get_role_dashboard_url(role: str) -> str:
    """Return the corresponding dashboard route for a given role."""
    if role == User.ROLE_ADMIN:
        return url_for("admin.dashboard")
    elif role == User.ROLE_LIBRARIAN:
        return url_for("librarian.dashboard")
    elif role == User.ROLE_STUDENT:
        return url_for("student.dashboard")
    return url_for("public.index")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    """Handle user login for all roles (Admin, Librarian, Student)."""
    if current_user.is_authenticated:
        return redirect(get_role_dashboard_url(current_user.role))

    form = LoginForm()
    if form.validate_on_submit():
        normalized_email = form.email.data.strip().lower()
        user = User.query.filter_by(email=normalized_email).first()

        # Generic error message to prevent account enumeration attacks
        if user and user.check_password(form.password.data):
            if not user.is_active:
                record_activity(
                    action=ActivityLog.ACTION_LOGIN_FAILED,
                    description="Login blocked: account is deactivated.",
                    user=user,
                    status=ActivityLog.STATUS_FAILED,
                    related_record_type="user",
                    related_record_id=user.id,
                )
                flash("This account has been deactivated. Please contact an administrator.", "danger")
                return render_template("auth/login.html", form=form)

            login_user(user, remember=form.remember_me.data)
            record_activity(
                action=ActivityLog.ACTION_LOGIN_SUCCESS,
                description=f"User signed in to {user.role} portal.",
                user=user,
                status=ActivityLog.STATUS_SUCCESS,
                related_record_type="user",
                related_record_id=user.id,
            )
            flash(f"Welcome back, {user.full_name}!", "success")

            # Validate next URL strictly against same-origin relative path tricks (//evil.com)
            next_page = request.args.get("next")
            if is_safe_redirect_url(next_page, host_url=request.host_url):
                return redirect(next_page)

            return redirect(get_role_dashboard_url(user.role))
        else:
            record_activity(
                action=ActivityLog.ACTION_LOGIN_FAILED,
                description=(
                    "Failed login attempt: invalid password."
                    if user
                    else "Failed login attempt: unrecognized email address."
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

    return render_template("auth/login.html", form=form)


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """Handle self-registration for students only."""
    if current_user.is_authenticated:
        return redirect(get_role_dashboard_url(current_user.role))

    form = StudentRegisterForm()
    if form.validate_on_submit():
        try:
            # Create user account with STUDENT role strictly enforced
            user = User(
                full_name=form.full_name.data.strip(),
                email=form.email.data.strip().lower(),
                role=User.ROLE_STUDENT,
                is_active=True,
            )
            user.set_password(form.password.data)
            db.session.add(user)
            db.session.flush()  # Obtain user.id

            # Create associated student profile
            student = Student(
                user_id=user.id,
                roll_number=form.roll_number.data.strip().upper(),
                department=form.department.data.strip(),
                academic_year=form.academic_year.data.strip(),
                phone_number=form.phone_number.data.strip() if form.phone_number.data else None,
            )
            db.session.add(student)
            db.session.flush()
            if not student.student_id:
                student.student_id = f"STU-{student.id:04d}"

            record_activity(
                action=ActivityLog.ACTION_STUDENT_REGISTERED,
                description=f"Self-registered student account ({student.display_student_id}, Roll: {student.roll_number}).",
                user=user,
                role=User.ROLE_STUDENT,
                status=ActivityLog.STATUS_SUCCESS,
                related_record_type="student",
                related_record_id=student.id,
                commit=False,
            )
            db.session.commit()

            flash("Registration successful! You can now sign in with your credentials.", "success")
            return redirect(url_for("auth.login"))
        except Exception:
            db.session.rollback()
            flash("An error occurred during registration. Please check your information and try again.", "danger")

    return render_template("auth/register.html", form=form)


@auth_bp.route("/logout")
@login_required
def logout():
    """Log out current user, record audit event, and clear session."""
    actor = current_user._get_current_object()
    record_activity(
        action=ActivityLog.ACTION_LOGOUT,
        description=f"{actor.full_name} signed out.",
        user=actor,
        status=ActivityLog.STATUS_SUCCESS,
        related_record_type="user",
        related_record_id=actor.id,
    )
    logout_user()
    session.clear()
    flash("You have been signed out successfully.", "info")
    return redirect(url_for("auth.login"))
