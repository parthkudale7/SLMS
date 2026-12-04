"""
Book & Category Management forms — Add/Edit Book and Category CRUD (Phase 4).
"""

import re
from datetime import datetime, timezone

from flask_wtf import FlaskForm
from flask_wtf.file import FileField
from wtforms import IntegerField, SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Length, NumberRange, Optional, ValidationError

from app import db
from app.models.book import Book
from app.models.category import Category
from app.services.book_service import validate_cover_image_file


ISBN_PATTERN = re.compile(r"^[A-Za-z0-9\-]+$")


class CategoryForm(FlaskForm):
    """Form for creating or updating a book category."""

    name = StringField(
        "Category Name",
        validators=[
            DataRequired(message="Category name is required."),
            Length(min=2, max=100, message="Category name must be between 2 and 100 characters."),
        ],
        render_kw={"placeholder": "e.g. Computer Science"},
    )
    description = TextAreaField(
        "Description",
        validators=[
            Optional(),
            Length(max=255, message="Description cannot exceed 255 characters."),
        ],
        render_kw={"placeholder": "Brief scope of books in this category (optional)", "rows": 2},
    )
    submit = SubmitField("Save Category")

    def __init__(self, category_id: int | None = None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.category_id = category_id

    def validate_name(self, field):
        """Ensure category name is unique (case-insensitive)."""
        normalized = (field.data or "").strip()
        if not normalized:
            raise ValidationError("Category name cannot be blank.")

        existing = Category.query.filter(Category.name.ilike(normalized)).first()
        if existing and existing.id != self.category_id:
            raise ValidationError("A category with this name already exists.")


class BookForm(FlaskForm):
    """Form for adding a new book or editing an existing book."""

    title = StringField(
        "Book Title",
        validators=[
            DataRequired(message="Book title is required."),
            Length(min=1, max=200, message="Book title cannot exceed 200 characters."),
        ],
        render_kw={"placeholder": "e.g. Clean Code: A Handbook of Agile Software Craftsmanship"},
    )
    isbn = StringField(
        "ISBN Number",
        validators=[
            DataRequired(message="ISBN number is required."),
            Length(min=3, max=32, message="ISBN must be between 3 and 32 characters."),
        ],
        render_kw={"placeholder": "e.g. 978-0-13-235088-4"},
    )
    author = StringField(
        "Author Name",
        validators=[
            DataRequired(message="Author name is required."),
            Length(min=1, max=150, message="Author name cannot exceed 150 characters."),
        ],
        render_kw={"placeholder": "e.g. Robert C. Martin"},
    )
    publisher = StringField(
        "Publisher",
        validators=[
            DataRequired(message="Publisher is required."),
            Length(min=1, max=150, message="Publisher cannot exceed 150 characters."),
        ],
        render_kw={"placeholder": "e.g. Prentice Hall"},
    )
    category_id = SelectField(
        "Category",
        coerce=int,
        validators=[DataRequired(message="Please select a category.")],
    )
    publication_year = IntegerField(
        "Publication Year",
        validators=[
            DataRequired(message="Publication year is required."),
            NumberRange(min=1450, max=datetime.now(timezone.utc).year + 1, message="Enter a valid publication year."),
        ],
        render_kw={"placeholder": "e.g. 2008"},
    )
    total_copies = IntegerField(
        "Total Copies",
        validators=[
            DataRequired(message="Total copies is required."),
            NumberRange(min=1, max=10000, message="Total copies must be between 1 and 10,000."),
        ],
        default=1,
        render_kw={"min": 1, "max": 10000},
    )
    description = TextAreaField(
        "Book Description",
        validators=[
            Optional(),
            Length(max=5000, message="Description cannot exceed 5,000 characters."),
        ],
        render_kw={"placeholder": "Summary, edition notes, or syllabus relevance (optional)", "rows": 4},
    )
    cover_image = FileField("Book Cover Image")
    submit = SubmitField("Save Book")

    def __init__(
        self,
        book_id: int | None = None,
        issued_copies: int = 0,
        *args,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.book_id = book_id
        self.issued_copies = max(0, int(issued_copies or 0))
        self.set_category_choices()

    def set_category_choices(self) -> None:
        """Populate category dropdown from database."""
        categories = Category.query.order_by(Category.name.asc()).all()
        choices = [(0, "-- Select Category --")] + [(c.id, c.name) for c in categories]
        self.category_id.choices = choices

    def validate_category_id(self, field):
        """Require a valid existing category selection."""
        if not field.data or field.data <= 0:
            raise ValidationError("Please select a valid category.")
        if not db.session.get(Category, field.data):
            raise ValidationError("Selected category does not exist.")

    def validate_isbn(self, field):
        """Validate ISBN format and enforce global uniqueness."""
        normalized = re.sub(r"\s+", "", (field.data or "").strip()).upper()
        if not normalized:
            raise ValidationError("ISBN number is required.")
        if not ISBN_PATTERN.match(normalized):
            raise ValidationError("ISBN may only contain letters, numbers, and hyphens.")

        existing = Book.query.filter(Book.isbn.ilike(normalized)).first()
        if existing and existing.id != self.book_id:
            raise ValidationError("A book with this ISBN already exists in the catalog.")

    def validate_total_copies(self, field):
        """Ensure total copies cannot drop below currently issued copies."""
        if field.data is not None and field.data < self.issued_copies:
            raise ValidationError(
                f"Total copies cannot be less than currently issued copies ({self.issued_copies})."
            )

    def validate_cover_image(self, field):
        """Validate optional cover image extension, file size, and magic header."""
        file_storage = field.data
        if file_storage and getattr(file_storage, "filename", ""):
            error = validate_cover_image_file(file_storage)
            if error:
                raise ValidationError(error)
