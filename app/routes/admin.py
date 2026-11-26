"""
Admin routes — Dashboard and future system administration features.
"""

from flask import Blueprint, render_template
from flask_login import login_required, current_user
from app.utils.decorators import admin_required
from app.models.user import User

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/dashboard")
@login_required
@admin_required
def dashboard():
    """Render the Admin Dashboard shell."""
    return render_template("admin/dashboard.html", user=current_user)


@admin_bp.route("/staff")
@login_required
@admin_required
def manage_staff():
    """
    Manage Staff — Prepared architecture for Phase 3+.
    Allows authenticated administrators to review librarian staff and prepares
    the interface for in-app staff onboarding.
    """
    librarians = User.query.filter_by(role=User.ROLE_LIBRARIAN).order_by(User.created_at.desc()).all()
    return render_template("admin/staff.html", user=current_user, librarians=librarians)
