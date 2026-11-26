"""
Authentication forms for login and student registration.
"""

from flask_wtf import FlaskForm
from wtforms import StringField, PasswordField, BooleanField, SubmitField
from wtforms.validators import DataRequired, Email, Length, EqualTo, Optional, ValidationError
from app.models.user import User
from app.models.student import Student


class LoginForm(FlaskForm):
    """Login form for all roles (Admin, Librarian, Student)."""

    email = StringField(
        "Email Address",
        validators=[
            DataRequired(message="Email address is required."),
            Email(message="Please enter a valid email address."),
            Length(max=120),
        ],
        render_kw={"placeholder": "name@institution.edu", "autocomplete": "email"},
    )
    password = PasswordField(
        "Password",
        validators=[
            DataRequired(message="Password is required."),
        ],
        render_kw={"placeholder": "Enter your password", "autocomplete": "current-password"},
    )
    remember_me = BooleanField("Remember me")
    submit = SubmitField("Sign In")


class StudentRegisterForm(FlaskForm):
    """Student self-registration form."""

    full_name = StringField(
        "Full Name",
        validators=[
            DataRequired(message="Full name is required."),
            Length(min=2, max=100, message="Full name must be between 2 and 100 characters."),
        ],
        render_kw={"placeholder": "e.g. Alex Johnson"},
    )
    roll_number = StringField(
        "Student Roll Number",
        validators=[
            DataRequired(message="Roll number is required."),
            Length(min=2, max=50, message="Roll number must be between 2 and 50 characters."),
        ],
        render_kw={"placeholder": "e.g. CS2026-042"},
    )
    email = StringField(
        "Email Address",
        validators=[
            DataRequired(message="Email address is required."),
            Email(message="Please enter a valid email address."),
            Length(max=120),
        ],
        render_kw={"placeholder": "student@institution.edu", "autocomplete": "email"},
    )
    phone_number = StringField(
        "Phone Number (Optional)",
        validators=[
            Optional(),
            Length(max=20, message="Phone number cannot exceed 20 characters."),
        ],
        render_kw={"placeholder": "+1 (555) 012-3456"},
    )
    department = StringField(
        "Department",
        validators=[
            DataRequired(message="Department is required."),
            Length(min=2, max=100, message="Department must be between 2 and 100 characters."),
        ],
        render_kw={"placeholder": "e.g. Computer Science & Engineering"},
    )
    academic_year = StringField(
        "Academic Year / Class",
        validators=[
            DataRequired(message="Academic year is required."),
            Length(min=2, max=50, message="Academic year must be between 2 and 50 characters."),
        ],
        render_kw={"placeholder": "e.g. 3rd Year / 2026"},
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
            DataRequired(message="Please confirm your password."),
            EqualTo("password", message="Passwords must match."),
        ],
        render_kw={"placeholder": "Repeat your password", "autocomplete": "new-password"},
    )
    submit = SubmitField("Create Student Account")

    def validate_email(self, field):
        """Ensure email address is unique."""
        normalized_email = field.data.strip().lower()
        if User.query.filter_by(email=normalized_email).first():
            raise ValidationError("An account with this email address is already registered.")

    def validate_roll_number(self, field):
        """Ensure student roll number is unique."""
        normalized_roll = field.data.strip().upper()
        if Student.query.filter_by(roll_number=normalized_roll).first():
            raise ValidationError("This roll number is already registered.")
