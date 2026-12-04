"""
Smart Library Management System — Application Factory.
"""

import logging
from logging.handlers import RotatingFileHandler
import os
import re
from flask import Flask, jsonify, render_template, request
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix

from app import __name__ as _app_pkg  # noqa: F401
from config import config, resolve_config_name

db = SQLAlchemy()
migrate = Migrate()
login_manager = LoginManager()
csrf = CSRFProtect()


def _configure_logging(app: Flask) -> None:
    """Configure structured rotating file logging for non-test environments."""
    if app.testing:
        return

    log_dir = app.config.get("LOG_DIR", "logs")
    os.makedirs(log_dir, exist_ok=True)
    log_path = os.path.join(log_dir, "slms.log")

    level_name = str(app.config.get("LOG_LEVEL", "INFO")).upper()
    log_level = getattr(logging, level_name, logging.INFO)

    already_configured = any(
        isinstance(h, RotatingFileHandler) and os.path.abspath(getattr(h, "baseFilename", "")) == os.path.abspath(log_path)
        for h in app.logger.handlers
    )
    if not already_configured:
        file_handler = RotatingFileHandler(log_path, maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8")
        file_handler.setLevel(log_level)
        file_handler.setFormatter(
            logging.Formatter("[%(asctime)s] %(levelname)s in %(module)s: %(message)s")
        )
        app.logger.addHandler(file_handler)

    app.logger.setLevel(log_level)


def is_valid_email(email: str) -> bool:
    """Validate email format using standard RFC-compliant regex pattern."""
    pattern = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"
    return bool(re.match(pattern, email.strip()))


def create_app(config_name: str | None = "default") -> Flask:
    """Create and configure the Flask application."""

    resolved_name = resolve_config_name(config_name)
    app = Flask(__name__)
    app.config.from_object(config[resolved_name])

    if resolved_name == "production" and not app.config.get("TESTING"):
        secret = str(app.config.get("SECRET_KEY") or "")
        if secret == "dev-secret-key-change-in-production" or len(secret) < 16:
            raise RuntimeError(
                "Refusing to start in production mode without a strong SECRET_KEY (>= 16 characters)."
            )

    if app.config.get("ENABLE_PROXY_FIX"):
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    _configure_logging(app)

    # ── Initialise extensions ──────────────────────────────────────
    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)

    # ── Configure Flask-Login ──────────────────────────────────────
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please sign in to access this page."
    login_manager.login_message_category = "warning"

    @login_manager.user_loader
    def load_user(user_id):
        from app.models.user import User

        try:
            user = db.session.get(User, int(user_id))
        except (ValueError, TypeError):
            return None
        # Revoke active sessions immediately if an admin deactivated the account
        if not user or not user.is_active:
            return None
        return user

    # ── Register blueprints ────────────────────────────────────────
    from app.routes.public import public_bp
    from app.routes.auth import auth_bp
    from app.routes.admin import admin_bp
    from app.routes.librarian import librarian_bp
    from app.routes.student import student_bp
    from app.routes.books import books_bp
    from app.routes.circulation import circulation_bp
    from app.routes.reports import reports_bp

    app.register_blueprint(public_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(librarian_bp)
    app.register_blueprint(student_bp)
    app.register_blueprint(books_bp)
    app.register_blueprint(circulation_bp)
    app.register_blueprint(reports_bp)

    def _wants_json_error() -> bool:
        if "/api/" in (request.path or ""):
            return True
        best = request.accept_mimetypes.best_match(["application/json", "text/html"])
        return best == "application/json" and (
            request.accept_mimetypes[best] > request.accept_mimetypes["text/html"]
        )

    # ── HTTP Security Headers ──────────────────────────────────────
    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")

        sensitive_prefixes = ("/admin", "/librarian", "/student", "/circulation", "/books", "/reports")
        if "/api/" in request.path or request.path.startswith(sensitive_prefixes):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
        return response

    # ── Error handlers ─────────────────────────────────────────────
    @app.errorhandler(403)
    def forbidden_error(error):
        if _wants_json_error():
            return jsonify({"status": "error", "message": "Access forbidden."}), 403
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found_error(error):
        if _wants_json_error():
            return jsonify({"status": "error", "message": "Requested resource was not found."}), 404
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def internal_error(error):
        db.session.rollback()
        app.logger.error("Unhandled internal server error on %s: %s", request.path, type(error).__name__)
        if _wants_json_error():
            return jsonify({"status": "error", "message": "An internal server error occurred."}), 500
        return render_template("errors/500.html"), 500

    @app.errorhandler(413)
    def payload_too_large(error):
        from flask import flash, redirect, url_for

        if _wants_json_error():
            return jsonify({"status": "error", "message": "Uploaded payload exceeds size limit."}), 413
        flash("Uploaded file is too large. Please choose a cover image under 2 MB.", "danger")
        return redirect(url_for("public.index")), 413

    # ── Context processors (available in every template) ───────────
    @app.context_processor
    def inject_globals():
        return dict(app_name=app.config.get("APP_NAME", "SLMS"))

    # ── CLI Commands for Secure User Provisioning ──────────────────
    import click

    @app.cli.command("create-admin")
    @click.option("--name", prompt="Admin Full Name", help="Full name of administrator")
    @click.option("--email", prompt="Admin Email Address", help="Institutional email address")
    @click.option(
        "--password",
        prompt=True,
        hide_input=True,
        confirmation_prompt=True,
        help="Secure account password",
    )
    def create_admin_cmd(name, email, password):
        """
        Securely provision the initial or additional administrator account.
        Prompts interactively, validates credentials, hashes password with Werkzeug,
        and assigns the ADMIN role. Never exposed via public web registration.
        """
        from app.models.user import User

        # Ensure database tables exist
        db.create_all()

        cleaned_name = name.strip()
        cleaned_email = email.strip().lower()

        # 1. Validation: Name
        if not cleaned_name or len(cleaned_name) < 2:
            click.secho("Error: Full name must be at least 2 characters.", fg="red", err=True)
            return

        # 2. Validation: Email format
        if not is_valid_email(cleaned_email):
            click.secho(f"Error: '{cleaned_email}' is not a valid email address.", fg="red", err=True)
            return

        # 3. Validation: Password strength
        if len(password) < 8:
            click.secho("Error: Password must be at least 8 characters long.", fg="red", err=True)
            return

        # 4. Validation: Duplicate email prevention
        existing = User.query.filter_by(email=cleaned_email).first()
        if existing:
            click.secho(
                f"Error: An account with email '{cleaned_email}' already exists (Role: {existing.role}).",
                fg="red",
                err=True,
            )
            return

        # 5. Create Admin User
        admin = User(
            full_name=cleaned_name,
            email=cleaned_email,
            role=User.ROLE_ADMIN,
            is_active=True,
        )
        admin.set_password(password)
        db.session.add(admin)
        db.session.commit()

        click.secho(
            f"✔ SUCCESS: Administrator account '{cleaned_email}' for '{cleaned_name}' created successfully.",
            fg="green",
            bold=True,
        )

    @app.cli.command("create-librarian")
    @click.option("--name", prompt="Librarian Full Name", help="Full name of librarian staff")
    @click.option("--email", prompt="Librarian Email Address", help="Institutional email address")
    @click.option(
        "--password",
        prompt=True,
        hide_input=True,
        confirmation_prompt=True,
        help="Secure account password",
    )
    def create_librarian_cmd(name, email, password):
        """
        Securely provision a librarian account during development / server setup.
        Prompts interactively, validates credentials, hashes password with Werkzeug,
        and assigns the LIBRARIAN role. Not permitted via public student registration.
        """
        from app.models.user import User

        # Ensure database tables exist
        db.create_all()

        cleaned_name = name.strip()
        cleaned_email = email.strip().lower()

        # 1. Validation: Name
        if not cleaned_name or len(cleaned_name) < 2:
            click.secho("Error: Full name must be at least 2 characters.", fg="red", err=True)
            return

        # 2. Validation: Email format
        if not is_valid_email(cleaned_email):
            click.secho(f"Error: '{cleaned_email}' is not a valid email address.", fg="red", err=True)
            return

        # 3. Validation: Password strength
        if len(password) < 8:
            click.secho("Error: Password must be at least 8 characters long.", fg="red", err=True)
            return

        # 4. Validation: Duplicate email prevention
        existing = User.query.filter_by(email=cleaned_email).first()
        if existing:
            click.secho(
                f"Error: An account with email '{cleaned_email}' already exists (Role: {existing.role}).",
                fg="red",
                err=True,
            )
            return

        # 5. Create Librarian User & Profile
        from app.models.librarian import Librarian

        librarian = User(
            full_name=cleaned_name,
            email=cleaned_email,
            role=User.ROLE_LIBRARIAN,
            is_active=True,
        )
        librarian.set_password(password)
        db.session.add(librarian)
        db.session.flush()

        lib_profile = Librarian(
            user_id=librarian.id,
            staff_id=f"LIB-{librarian.id:04d}",
            department="General Library",
        )
        db.session.add(lib_profile)
        db.session.commit()

        click.secho(
            f"✔ SUCCESS: Librarian account '{cleaned_email}' for '{cleaned_name}' created successfully.",
            fg="green",
            bold=True,
        )

    @app.cli.command("run-scheduled-backup")
    @click.option("--force", is_flag=True, help="Run scheduled backup immediately regardless of elapsed interval.")
    def run_scheduled_backup_cmd(force):
        """Execute scheduled database backup if enabled and interval elapsed (Task Scheduler / cron)."""
        from app.services.backup_service import run_scheduled_backup_if_due

        res = run_scheduled_backup_if_due(force=force)
        if not res.get("ran"):
            click.echo(f"Skipped: {res.get('reason')}")
        elif res.get("error"):
            click.secho(f"Scheduled backup failed: {res['error']}", fg="red", err=True)
        else:
            rec = res["record"]
            click.secho(
                f"Scheduled backup succeeded: {rec.filename} ({rec.total_records} rows, pruned={res.get('pruned_count', 0)})",
                fg="green",
            )

    return app
