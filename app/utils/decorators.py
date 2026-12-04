"""
Role-based authorization decorators for SLMS.
"""

from functools import wraps
from flask import abort, flash, jsonify, redirect, url_for
from flask_login import current_user, logout_user


def role_required(*roles):
    """
    Decorator requiring an authenticated, active user belonging to one of `roles`.
    Aborts with 403 Forbidden if unauthorized or logs out deactivated users.
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                flash("Please log in to access this page.", "warning")
                return redirect(url_for("auth.login"))

            if not getattr(current_user, "is_active", False):
                logout_user()
                flash("Your account has been deactivated. Please contact an administrator.", "danger")
                return redirect(url_for("auth.login"))

            if current_user.role not in roles:
                abort(403)

            return f(*args, **kwargs)
        return decorated_function
    return decorator


def admin_required(f):
    """Convenience decorator for admin-only HTML routes."""
    return role_required("ADMIN")(f)


def admin_api_required(f):
    """
    Authorization decorator for admin-only JSON API endpoints.
    Returns 401 JSON if unauthenticated/inactive and 403 JSON for non-admin roles.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not getattr(current_user, "is_active", False):
            return (
                jsonify({"status": "error", "message": "Authentication required."}),
                401,
            )

        if current_user.role != "ADMIN":
            return (
                jsonify({"status": "error", "message": "Administrator access required."}),
                403,
            )

        return f(*args, **kwargs)
    return decorated_function


def librarian_required(f):
    """Convenience decorator for librarian-only routes."""
    return role_required("LIBRARIAN")(f)


def staff_required(f):
    """Decorator permitting both ADMIN and LIBRARIAN roles (blocks STUDENT)."""
    return role_required("ADMIN", "LIBRARIAN")(f)


def staff_api_required(f):
    """JSON API authorization decorator permitting ADMIN and LIBRARIAN roles."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not getattr(current_user, "is_active", False):
            return (
                jsonify({"status": "error", "message": "Authentication required."}),
                401,
            )
        if current_user.role not in ("ADMIN", "LIBRARIAN"):
            return (
                jsonify({"status": "error", "message": "Staff access required."}),
                403,
            )
        return f(*args, **kwargs)
    return decorated_function


def student_required(f):
    """Convenience decorator for student routes."""
    return role_required("STUDENT")(f)
