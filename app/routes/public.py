"""
Public-facing routes — landing page, informational pages, and root auth redirects.
"""

from flask import Blueprint, jsonify, redirect, render_template, url_for
from flask_login import current_user
from sqlalchemy import text

from app import db

public_bp = Blueprint("public", __name__)


@public_bp.route("/")
def index():
    """Render the public landing page."""
    return render_template("public/index.html")


@public_bp.route("/health")
def health_check():
    """Lightweight liveness & database connectivity probe for deployment monitors."""
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify({"status": "ok", "database": "connected"}), 200
    except Exception:
        db.session.rollback()
        return jsonify({"status": "degraded", "database": "unavailable"}), 503


@public_bp.route("/login")
def login_redirect():
    """Convenience redirect from /login to /auth/login."""
    return redirect(url_for("auth.login"))


@public_bp.route("/register")
def register_redirect():
    """Convenience redirect from /register to /auth/register."""
    return redirect(url_for("auth.register"))


@public_bp.route("/logout")
def logout_redirect():
    """Convenience redirect from /logout to /auth/logout."""
    return redirect(url_for("auth.logout"))
