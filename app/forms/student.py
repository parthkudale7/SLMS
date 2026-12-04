"""
Admin Student Management forms — Add Student and Edit Student (Phase 3.3).
"""

from flask_wtf import FlaskForm
from wtforms import PasswordField, StringField, SubmitField
from wtforms.validators import DataRequired, Email, EqualTo, Length, Optional, ValidationError

from app.models.student import Student
from app.models.user import User


class AdminAddStudentForm(FlaskForm):
    """Form for administrators to create a new student account."""

    full_name = StringField(
        "Full Name",
        validators=[
            DataRequired(message="Full name is required."),
            Length(min=2, max=100, message="Full name must be between 2 and 100 characters."),
        ],
        render_kw={"placeholder": "e.g. Priya Sharma"},
    )
    email = StringField(
        "Email Address",
        validators=[
            DataRequired(message="Email address is required."),
            Email(message="Please enter a valid email address."),
            Length(max=120),
        ],
        render_kw={"placeholder": "student@institution.edu"},
    )
    student_id = StringField(
        "Student ID",
        validators=[
            DataRequired(message="Student ID is required."),
            Length(min=2, max=50, message="Student ID must be between 2 and 50 characters."),
        ],
        render_kw={"placeholder": "e.g. STU-2026-001"},
    )
    roll_number = StringField(
        "Roll Number",
        validators=[
            DataRequired(message="Roll number is required."),
            Length(min=2, max=50, message="Roll number must be between 2 and 50 characters."),
        ],
        render_kw={"placeholder": "e.g. CS2026-042"},
    )
    department = StringField(
        "Department",
        validators=[
            DataRequired(message="Department is required."),
            Length(min=2, max=100, message="Department must be between 2 and 100 characters."),
        ],
        render_kw={"placeholder": "e.g. Computer Science"},
    )
    academic_year = StringField(
        "Academic Year",
        validators=[
            DataRequired(message="Academic year is required."),
            Length(min=2, max=50, message="Academic year must be between 2 and 50 characters."),
        ],
        render_kw={"placeholder": "e.g. 2026 / 3rd Year"},
    )
    phone_number = StringField(
        "Phone Number",
        validators=[
            Optional(),
            Length(max=20, message="Phone number cannot exceed 20 characters."),
        ],
        render_kw={"placeholder": "Optional contact number"},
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
    submit = SubmitField("Create Student")

    def validate_email(self, field):
        """Prevent duplicate email addresses."""
        normalized = field.data.strip().lower()
        if User.query.filter_by(email=normalized).first():
            raise ValidationError("An account with this email address already exists.")

    def validate_student_id(self, field):
        """Prevent duplicate institutional student IDs."""
        normalized = field.data.strip().upper()
        if Student.query.filter_by(student_id=normalized).first():
            raise ValidationError("This Student ID is already assigned to another student.")

    def validate_roll_number(self, field):
        """Prevent duplicate roll numbers."""
        normalized = field.data.strip().upper()
        if Student.query.filter_by(roll_number=normalized).first():
            raise ValidationError("This Roll Number is already registered.")


class AdminEditStudentForm(FlaskForm):
    """Form for administrators to update an existing student profile."""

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
    student_id = StringField(
        "Student ID",
        validators=[
            Optional(),
            Length(min=2, max=50, message="Student ID must be between 2 and 50 characters."),
        ],
    )
    roll_number = StringField(
        "Roll Number",
        validators=[
            DataRequired(message="Roll number is required."),
            Length(min=2, max=50, message="Roll number must be between 2 and 50 characters."),
        ],
    )
    department = StringField(
        "Department",
        validators=[
            DataRequired(message="Department is required."),
            Length(min=2, max=100, message="Department must be between 2 and 100 characters."),
        ],
    )
    academic_year = StringField(
        "Academic Year",
        validators=[
            DataRequired(message="Academic year is required."),
            Length(min=2, max=50, message="Academic year must be between 2 and 50 characters."),
        ],
    )
    phone_number = StringField(
        "Phone Number",
        validators=[
            Optional(),
            Length(max=20, message="Phone number cannot exceed 20 characters."),
        ],
    )
    submit = SubmitField("Save Changes")

    def __init__(self, original_user_id: int, original_student_pk: int, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.original_user_id = original_user_id
        self.original_student_pk = original_student_pk

    def validate_email(self, field):
        """Ensure edited email does not collide with another user."""
        normalized = field.data.strip().lower()
        existing = User.query.filter(
            User.email == normalized,
            User.id != self.original_user_id,
        ).first()
        if existing:
            raise ValidationError("Another account already uses this email address.")

    def validate_student_id(self, field):
        """Ensure edited student ID does not collide with another student."""
        if not field.data or not field.data.strip():
            return
        normalized = field.data.strip().upper()
        existing = Student.query.filter(
            Student.student_id == normalized,
            Student.id != self.original_student_pk,
        ).first()
        if existing:
            raise ValidationError("Another student already has this Student ID.")

    def validate_roll_number(self, field):
        """Ensure edited roll number does not collide with another student."""
        normalized = field.data.strip().upper()
        existing = Student.query.filter(
            Student.roll_number == normalized,
            Student.id != self.original_student_pk,
        ).first()
        if existing:
            raise ValidationError("Another student already has this Roll Number.")

