"""
Smart Library Management System — Application Factory.
"""

import re
from flask import Flask, render_template
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect

from config import config

db = SQLAlchemy()
migrate = Migrate()
login_manager = LoginManager()
csrf = CSRFProtect()


def is_valid_email(email: str) -> bool:
    """Validate email format using standard RFC-compliant regex pattern."""
    pattern = r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$"
    return bool(re.match(pattern, email.strip()))


def create_app(config_name: str = "default") -> Flask:
    """Create and configure the Flask application."""

    app = Flask(__name__)
    app.config.from_object(config[config_name])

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
            return User.query.get(int(user_id))
        except (ValueError, TypeError):
            return None

    # ── Register blueprints ────────────────────────────────────────
    from app.routes.public import public_bp
    from app.routes.auth import auth_bp
    from app.routes.admin import admin_bp
    from app.routes.librarian import librarian_bp
    from app.routes.student import student_bp

    app.register_blueprint(public_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(librarian_bp)
    app.register_blueprint(student_bp)

    # ── Error handlers ─────────────────────────────────────────────
    @app.errorhandler(403)
    def forbidden_error(error):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found_error(error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def internal_error(error):
        db.session.rollback()
        return render_template("errors/500.html"), 500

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

        # 5. Create Librarian User
        librarian = User(
            full_name=cleaned_name,
            email=cleaned_email,
            role=User.ROLE_LIBRARIAN,
            is_active=True,
        )
        librarian.set_password(password)
        db.session.add(librarian)
        db.session.commit()

        click.secho(
            f"✔ SUCCESS: Librarian account '{cleaned_email}' for '{cleaned_name}' created successfully.",
            fg="green",
            bold=True,
        )

    return app
