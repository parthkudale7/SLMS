"""
Announcement Form — Staff Announcements to Students (Phase 9.5).
"""

from flask_wtf import FlaskForm
from wtforms import SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Length


class AnnouncementForm(FlaskForm):
    """Validated announcement broadcast form for Admin and Librarian staff."""

    title = StringField(
        "Announcement Title",
        validators=[
            DataRequired(message="Announcement title is required."),
            Length(min=3, max=160, message="Title must be between 3 and 160 characters."),
        ],
        render_kw={"placeholder": "e.g. Extended Exam-Week Library Hours"},
    )
    target_audience = SelectField(
        "Target Audience",
        choices=[("ALL_STUDENTS", "All Active Students")],
    )
    message = TextAreaField(
        "Message",
        validators=[
            DataRequired(message="Announcement message is required."),
            Length(min=5, max=2000, message="Message must be between 5 and 2000 characters."),
        ],
        render_kw={"rows": 4, "placeholder": "Write a clear library notice or reading announcement for students..."},
    )
    submit = SubmitField("Publish Announcement")
