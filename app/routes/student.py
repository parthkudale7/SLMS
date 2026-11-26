"""
Student routes — Dashboard and future student circulation/catalog features.
"""

from flask import Blueprint, render_template
from flask_login import login_required, current_user
from app.utils.decorators import student_required

student_bp = Blueprint("student", __name__, url_prefix="/student")


@student_bp.route("/dashboard")
@login_required
@student_required
def dashboard():
    """Render the Student Dashboard shell."""
    return render_template("student/dashboard.html", user=current_user, student=current_user.student)
