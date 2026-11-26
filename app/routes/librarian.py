"""
Librarian routes — Dashboard and future circulation/inventory features.
"""

from flask import Blueprint, render_template
from flask_login import login_required, current_user
from app.utils.decorators import librarian_required

librarian_bp = Blueprint("librarian", __name__, url_prefix="/librarian")


@librarian_bp.route("/dashboard")
@login_required
@librarian_required
def dashboard():
    """Render the Librarian Dashboard shell."""
    return render_template("librarian/dashboard.html", user=current_user)
