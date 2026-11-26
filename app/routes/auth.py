"""
Authentication routes for SLMS — Login, Student Registration, Logout.
"""

from flask import Blueprint, render_template, redirect, url_for, flash, request
from flask_login import login_user, logout_user, login_required, current_user
from app import db
from app.models.user import User
from app.models.student import Student
from app.forms.auth import LoginForm, StudentRegisterForm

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
                flash("This account has been deactivated. Please contact an administrator.", "danger")
                return render_template("auth/login.html", form=form)

            login_user(user, remember=form.remember_me.data)
            flash(f"Welcome back, {user.full_name}!", "success")

            # Validate next URL to avoid open redirect vulnerabilities
            next_page = request.args.get("next")
            if next_page and next_page.startswith("/"):
                return redirect(next_page)

            return redirect(get_role_dashboard_url(user.role))
        else:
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
            db.session.commit()

            flash("Registration successful! You can now sign in with your credentials.", "success")
            return redirect(url_for("auth.login"))
        except Exception as e:
            db.session.rollback()
            flash("An error occurred during registration. Please check your information and try again.", "danger")

    return render_template("auth/register.html", form=form)


@auth_bp.route("/logout")
@login_required
def logout():
    """Log out current user and clear session."""
    logout_user()
    flash("You have been signed out successfully.", "info")
    return redirect(url_for("auth.login"))
