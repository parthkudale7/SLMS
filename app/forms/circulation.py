"""
Circulation & Library Rules Forms (Phase 5).
"""

from datetime import date, timedelta

from flask_wtf import FlaskForm
from sqlalchemy.orm import joinedload
from wtforms import DateField, DecimalField, IntegerField, SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Length, NumberRange, Optional, ValidationError

from app.models.book import Book
from app.models.fine_payment import FinePayment
from app.models.library_rule import LibraryRule
from app.models.student import Student
from app.models.user import User


class IssueBookForm(FlaskForm):
    """Form for issuing an available book copy to an active student."""

    student_id = SelectField(
        "Student Selection",
        coerce=int,
        validate_choice=False,
        validators=[DataRequired(message="Please select a student.")],
    )
    book_id = SelectField(
        "Book Selection",
        coerce=int,
        validate_choice=False,
        validators=[DataRequired(message="Please select a book.")],
    )
    issue_date = DateField(
        "Issue Date",
        format="%Y-%m-%d",
        validators=[DataRequired(message="Issue date is required.")],
        default=date.today,
    )
    due_date = DateField(
        "Due Date",
        format="%Y-%m-%d",
        validators=[DataRequired(message="Due date is required.")],
    )
    remarks = TextAreaField(
        "Remarks (Optional)",
        validators=[Optional(), Length(max=255, message="Remarks cannot exceed 255 characters.")],
        render_kw={"rows": 2, "placeholder": "Optional condition note or desk reference"},
    )
    submit = SubmitField("Issue Book")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.populate_choices()
        if not self.is_submitted() and not self.due_date.data:
            rules = LibraryRule.get_active_rules()
            base_issue = self.issue_date.data or date.today()
            self.due_date.data = base_issue + timedelta(days=rules.default_borrow_days)

    def populate_choices(self) -> None:
        """Load active students and available books dynamically from the database."""
        active_students = (
            Student.query.join(User, Student.user_id == User.id)
            .options(joinedload(Student.user))
            .filter(User.role == User.ROLE_STUDENT, User.is_active.is_(True))
            .order_by(User.full_name.asc())
            .all()
        )
        self.student_id.choices = [(0, "-- Select Active Student --")] + [
            (s.id, f"{s.display_student_id} — {s.user.full_name} ({s.roll_number})")
            for s in active_students
        ]

        available_books = (
            Book.query.filter(Book.available_copies > 0)
            .order_by(Book.title.asc())
            .all()
        )
        self.book_id.choices = [(0, "-- Select Available Book --")] + [
            (b.id, f"{b.title} (ISBN: {b.isbn} · {b.available_copies} avail.)")
            for b in available_books
        ]

    def validate_student_id(self, field):
        if not field.data or field.data <= 0:
            raise ValidationError("Please select a valid active student.")

    def validate_book_id(self, field):
        if not field.data or field.data <= 0:
            raise ValidationError("Please select an available book.")

    def validate_issue_date(self, field):
        if field.data and field.data > date.today():
            raise ValidationError("Issue date cannot be in the future.")

    def validate_due_date(self, field):
        if field.data and self.issue_date.data and field.data < self.issue_date.data:
            raise ValidationError("Due date cannot be earlier than the issue date.")


class ReturnBookForm(FlaskForm):
    """Form for confirming book return."""

    return_date = DateField(
        "Return Date",
        format="%Y-%m-%d",
        validators=[DataRequired(message="Return date is required.")],
        default=date.today,
    )
    remarks = StringField(
        "Return Condition / Remarks",
        validators=[Optional(), Length(max=255)],
        render_kw={"placeholder": "Optional condition note upon return"},
    )
    submit = SubmitField("Confirm Return")

    def validate_return_date(self, field):
        if field.data and field.data > date.today():
            raise ValidationError("Return date cannot be in the future.")


class FinePaymentForm(FlaskForm):
    """Form for recording an overdue fine payment."""

    amount_paid = DecimalField(
        "Amount Paid",
        places=2,
        validators=[
            DataRequired(message="Payment amount is required."),
            NumberRange(min=0.01, message="Payment amount must be greater than zero."),
        ],
    )
    payment_method = SelectField(
        "Payment Method",
        choices=[(m, m) for m in FinePayment.METHODS],
        validators=[DataRequired(message="Payment method is required.")],
    )
    notes = StringField(
        "Payment Notes",
        validators=[Optional(), Length(max=255)],
        render_kw={"placeholder": "Optional receipt or desk reference"},
    )
    submit = SubmitField("Record Fine Payment")


class LibraryRuleForm(FlaskForm):
    """Form for administrators to configure library borrowing and fine policies."""

    max_books_per_student = IntegerField(
        "Maximum Books Per Student",
        validators=[
            DataRequired(message="Maximum books limit is required."),
            NumberRange(min=1, max=50, message="Limit must be between 1 and 50 books."),
        ],
    )
    default_borrow_days = IntegerField(
        "Default Borrowing Duration (Days)",
        validators=[
            DataRequired(message="Default borrowing duration is required."),
            NumberRange(min=1, max=365, message="Duration must be between 1 and 365 days."),
        ],
    )
    fine_per_day = DecimalField(
        "Fine Per Overdue Day",
        places=2,
        validators=[
            DataRequired(message="Fine per overdue day is required."),
            NumberRange(min=0, max=10000, message="Fine per day must be 0 or greater."),
        ],
    )
    submit = SubmitField("Save Borrowing Rules")
