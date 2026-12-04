"""
Admin Librarian Management forms — Add, Edit, and Password Reset (Phase 3.4).
"""

from typing import Optional

from flask_wtf import FlaskForm
from wtforms import PasswordField, StringField, SubmitField
from wtforms.validators import DataRequired, Email, EqualTo, Length, Optional as OptValidator, ValidationError

from app.models.librarian import Librarian
from app.models.user import User


class AdminAddLibrarianForm(FlaskForm):
    """Form for administrators to create a new librarian account (LIBRARIAN role enforced)."""

    full_name = StringField(
        "Full Name",
        validators=[
            DataRequired(message="Full name is required."),
            Length(min=2, max=100, message="Full name must be between 2 and 100 characters."),
        ],
        render_kw={"placeholder": "e.g. Eleanor Vance"},
    )
    email = StringField(
        "Email Address",
        validators=[
            DataRequired(message="Email address is required."),
            Email(message="Please enter a valid email address."),
            Length(max=120),
        ],
        render_kw={"placeholder": "librarian@institution.edu"},
    )
    staff_id = StringField(
        "Staff ID",
        validators=[
            DataRequired(message="Staff ID is required."),
            Length(min=2, max=50, message="Staff ID must be between 2 and 50 characters."),
        ],
        render_kw={"placeholder": "e.g. LIB-2026-001"},
    )
    phone_number = StringField(
        "Phone Number",
        validators=[
            OptValidator(),
            Length(max=20, message="Phone number cannot exceed 20 characters."),
        ],
        render_kw={"placeholder": "Optional contact number"},
    )
    department = StringField(
        "Department",
        validators=[
            DataRequired(message="Department is required."),
            Length(min=2, max=100, message="Department must be between 2 and 100 characters."),
        ],
        render_kw={"placeholder": "e.g. Circulation & Reference"},
    )
    password = PasswordField(
        "Password",
        validators=[
            DataRequired(message="Password is required."),
            Length(min=8, message="Password must be at least 8 characters long."),
        ],
        render_kw={"placeholder": "Minimum 8 characters", "autocomplete": "new-password"},
    )
    confirm_password = PasswordField(
        "Confirm Password",
        validators=[
            DataRequired(message="Please confirm the password."),
            EqualTo("password", message="Passwords must match."),
        ],
        render_kw={"placeholder": "Repeat password", "autocomplete": "new-password"},
    )
    submit = SubmitField("Create Librarian")

    def validate_email(self, field):
        """Prevent duplicate email addresses across all users."""
        normalized = field.data.strip().lower()
        if User.query.filter_by(email=normalized).first():
            raise ValidationError("An account with this email address already exists.")

    def validate_staff_id(self, field):
        """Prevent duplicate institutional staff IDs."""
        normalized = field.data.strip().upper()
        if Librarian.query.filter_by(staff_id=normalized).first():
            raise ValidationError("This Staff ID is already assigned to another librarian.")


class AdminEditLibrarianForm(FlaskForm):
    """Form for administrators to update librarian profile information (never alters password)."""

    full_name = StringField(
        "Full Name",
        validators=[
            DataRequired(message="Full name is required."),
            Length(min=2, max=100, message="Full name must be between 2 and 100 characters."),
        ],
    )
    email = StringField(
        "Email Address",
        validators=[
            DataRequired(message="Email address is required."),
            Email(message="Please enter a valid email address."),
            Length(max=120),
        ],
    )
    staff_id = StringField(
        "Staff ID",
        validators=[
            DataRequired(message="Staff ID is required."),
            Length(min=2, max=50, message="Staff ID must be between 2 and 50 characters."),
        ],
    )
    phone_number = StringField(
        "Phone Number",
        validators=[
            OptValidator(),
            Length(max=20, message="Phone number cannot exceed 20 characters."),
        ],
    )
    department = StringField(
        "Department",
        validators=[
            DataRequired(message="Department is required."),
            Length(min=2, max=100, message="Department must be between 2 and 100 characters."),
        ],
    )
    submit = SubmitField("Save Changes")

    def __init__(
        self,
        original_user_id: int,
        original_librarian_pk: Optional[int],
        *args,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.original_user_id = original_user_id
        self.original_librarian_pk = original_librarian_pk

    def validate_email(self, field):
        """Ensure updated email does not collide with another user."""
        normalized = field.data.strip().lower()
        existing = User.query.filter(
            User.email == normalized,
            User.id != self.original_user_id,
        ).first()
        if existing:
            raise ValidationError("Another account already uses this email address.")

    def validate_staff_id(self, field):
        """Ensure updated Staff ID does not collide with another librarian."""
        normalized = field.data.strip().upper()
        query = Librarian.query.filter(Librarian.staff_id == normalized)
        if self.original_librarian_pk is not None:
            query = query.filter(Librarian.id != self.original_librarian_pk)
        if query.first():
            raise ValidationError("Another librarian already has this Staff ID.")


class AdminResetLibrarianPasswordForm(FlaskForm):
    """Separate secure form for administrator-initiated librarian password reset."""

    new_password = PasswordField(
        "New Password",
        validators=[
            DataRequired(message="New password is required."),
            Length(min=8, message="Password must be at least 8 characters long."),
        ],
        render_kw={"placeholder": "Minimum 8 characters", "autocomplete": "new-password"},
    )
    confirm_password = PasswordField(
        "Confirm New Password",
        validators=[
            DataRequired(message="Please confirm the new password."),
            EqualTo("new_password", message="Passwords must match."),
        ],
        render_kw={"placeholder": "Repeat new password", "autocomplete": "new-password"},
    )
    submit = SubmitField("Reset Password")
