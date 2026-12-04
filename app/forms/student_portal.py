"""
Student Portal Forms — Profile Update & Secure Password Change (Phase 7).
"""

from flask_wtf import FlaskForm
from wtforms import PasswordField, StringField, SubmitField
from wtforms.validators import DataRequired, EqualTo, Length, Optional, ValidationError


class StudentProfileUpdateForm(FlaskForm):
    """Permitted personal fields a logged-in student may update."""

    full_name = StringField(
        "Full Name",
        validators=[
            DataRequired(message="Full name is required."),
            Length(min=2, max=100, message="Full name must be between 2 and 100 characters."),
        ],
        render_kw={"placeholder": "Your full name"},
    )
    phone_number = StringField(
        "Phone Number",
        validators=[
            Optional(),
            Length(max=20, message="Phone number cannot exceed 20 characters."),
        ],
        render_kw={"placeholder": "Contact phone number (optional)"},
    )
    reading_interests = StringField(
        "Reading Interests",
        validators=[
            Optional(),
            Length(max=255, message="Reading interests cannot exceed 255 characters."),
        ],
        render_kw={"placeholder": "e.g. Algorithms, AI, Distributed Systems, Fiction"},
    )
    submit = SubmitField("Save Profile")


class StudentPasswordChangeForm(FlaskForm):
    """Secure password change form requiring current password verification."""

    current_password = PasswordField(
        "Current Password",
        validators=[DataRequired(message="Please enter your current password.")],
        render_kw={"autocomplete": "current-password", "placeholder": "Enter current password"},
    )
    new_password = PasswordField(
        "New Password",
        validators=[
            DataRequired(message="Please enter a new password."),
            Length(min=8, max=128, message="New password must be at least 8 characters long."),
        ],
        render_kw={"autocomplete": "new-password", "placeholder": "Minimum 8 characters"},
    )
    confirm_password = PasswordField(
        "Confirm New Password",
        validators=[
            DataRequired(message="Please confirm your new password."),
            EqualTo("new_password", message="New passwords must match."),
        ],
        render_kw={"autocomplete": "new-password", "placeholder": "Repeat new password"},
    )
    submit = SubmitField("Change Password")

    def validate_new_password(self, field):
        """Ensure new password differs from current password."""
        if self.current_password.data and field.data == self.current_password.data:
            raise ValidationError("New password must be different from your current password.")
