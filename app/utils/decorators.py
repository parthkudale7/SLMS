"""
Role-based authorization decorators for SLMS.
"""

from functools import wraps
from flask import abort, flash, redirect, url_for
from flask_login import current_user


def role_required(*roles):
    """
    Decorator requiring that the logged-in user belongs to one of the specified roles.
    Aborts with 403 Forbidden if unauthorized.
    """
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                flash("Please log in to access this page.", "warning")
                return redirect(url_for("auth.login"))

            if current_user.role not in roles:
                abort(403)

            return f(*args, **kwargs)
        return decorated_function
    return decorator


def admin_required(f):
    """Convenience decorator for admin-only routes."""
    return role_required("ADMIN")(f)


def librarian_required(f):
    """Convenience decorator for librarian routes."""
    return role_required("LIBRARIAN")(f)


def student_required(f):
    """Convenience decorator for student routes."""
    return role_required("STUDENT")(f)
