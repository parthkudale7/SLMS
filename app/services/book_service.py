"""
Book & Category Management Service Layer (Phase 4).

Provides:
- Real database summary statistics for the Book Management Dashboard
- Cover image validation (extension, size, magic bytes), UUID storage, and cleanup
- Paginated book catalog search & filtering (title, author, ISBN, category, availability)
- Active circulation / deletion safety checks compatible with Phase 5+ tables
"""

import os
import uuid
from typing import Any, Optional

from flask import current_app
from sqlalchemy import func, inspect, or_, text
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from app import db
from app.models.book import Book
from app.models.category import Category


UPLOAD_SUBDIR = os.path.join("uploads", "books")
CIRCULATION_TABLE_CANDIDATES = ("book_issues", "issued_books", "borrowings", "transactions")
ACTIVE_ISSUE_STATUSES = ("issued", "borrowed", "overdue", "active")


def get_book_dashboard_stats() -> dict[str, int]:
    """Compute real-time inventory metrics from the database."""
    totals = db.session.query(
        func.count(Book.id),
        func.coalesce(func.sum(Book.total_copies), 0),
        func.coalesce(func.sum(Book.available_copies), 0),
    ).first()

    total_titles = int(totals[0] or 0)
    total_copies = int(totals[1] or 0)
    available_copies = int(totals[2] or 0)
    issued_copies = max(0, total_copies - available_copies)
    available_titles = Book.query.filter(Book.available_copies > 0).count()
    out_of_stock_titles = Book.query.filter(Book.available_copies <= 0).count()
    total_categories = Category.query.count()

    return {
        "total_books": total_titles,
        "total_copies": total_copies,
        "available_books": available_copies,
        "available_titles": available_titles,
        "issued_books": issued_copies,
        "out_of_stock_books": out_of_stock_titles,
        "total_categories": total_categories,
    }


def query_books(
    search: str = "",
    category_id: Optional[int] = None,
    availability: str = "",
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
    sort_by: str = "newest",
    page: int = 1,
    per_page: int = 10,
):
    """Build filtered, smart-searched, sorted, and paginated query for library books."""
    from app.services.smart_search_service import smart_search_books

    safe_per_page = min(max(1, int(per_page or 10)), 50)
    cleaned_search = (search or "").strip()
    cleaned_sort = (sort_by or ("relevance" if cleaned_search else "newest")).strip().lower()

    if cleaned_search or (cleaned_sort not in ("newest", "oldest")):
        effective_sort = "relevance" if (cleaned_search and cleaned_sort in ("newest", "oldest", "relevance")) else cleaned_sort
        result = smart_search_books(
            search=cleaned_search,
            category_id=category_id,
            availability=availability,
            year_from=year_from,
            year_to=year_to,
            sort_by=effective_sort,
            page=page,
            per_page=safe_per_page,
            paginate=True,
        )
        return result["pagination"]

    query = Book.query.join(Category, Book.category_id == Category.id)

    if category_id and category_id > 0:
        query = query.filter(Book.category_id == category_id)

    if availability == "available":
        query = query.filter(Book.available_copies > 0)
    elif availability == "out_of_stock":
        query = query.filter(Book.available_copies <= 0)

    if year_from and year_from > 0:
        query = query.filter(Book.publication_year >= int(year_from))
    if year_to and year_to > 0:
        query = query.filter(Book.publication_year <= int(year_to))

    order_clause = (
        (Book.created_at.asc(), Book.id.asc())
        if cleaned_sort == "oldest"
        else (Book.created_at.desc(), Book.id.desc())
    )
    return query.order_by(*order_clause).paginate(
        page=max(1, page),
        per_page=safe_per_page,
        error_out=False,
    )


def _has_valid_image_magic_bytes(header: bytes, ext: str) -> bool:
    """Verify binary signature matches declared image extension."""
    if ext in ("jpg", "jpeg"):
        return header.startswith(b"\xff\xd8\xff")
    if ext == "png":
        return header.startswith(b"\x89PNG\r\n\x1a\n")
    if ext == "webp":
        return len(header) >= 12 and header[:4] == b"RIFF" and header[8:12] == b"WEBP"
    return False


def validate_cover_image_file(file_storage: FileStorage) -> Optional[str]:
    """
    Validate an uploaded book cover image for extension, byte size, and magic header.
    Returns None when valid, or an error message string when invalid.
    """
    if not file_storage or not file_storage.filename:
        return None

    allowed = set(current_app.config.get("ALLOWED_IMAGE_EXTENSIONS", {"jpg", "jpeg", "png", "webp"}))
    max_bytes = int(current_app.config.get("MAX_BOOK_COVER_BYTES", 2 * 1024 * 1024))

    filename = secure_filename(file_storage.filename)
    if "." not in filename:
        return "Cover image must include a valid file extension (JPG, PNG, or WEBP)."

    ext = filename.rsplit(".", 1)[1].lower()
    if ext not in allowed:
        return f"Invalid image format '.{ext}'. Allowed formats: JPG, JPEG, PNG, WEBP."

    stream = file_storage.stream
    current_pos = stream.tell()
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(0)
    header = stream.read(16)
    stream.seek(current_pos)

    if size <= 0:
        return "Uploaded cover image file is empty."

    if size > max_bytes:
        max_mb = max_bytes / (1024 * 1024)
        return f"Cover image exceeds the maximum allowed size of {max_mb:.0f} MB."

    if not _has_valid_image_magic_bytes(header, ext):
        return "Uploaded file does not match a valid JPG, PNG, or WEBP image signature."

    return None


def save_cover_image(file_storage: FileStorage) -> Optional[str]:
    """
    Persist a validated cover image under app/static/uploads/books/ with a UUID filename.
    Returns the static-relative forward-slash path (e.g. 'uploads/books/<uuid>.jpg').
    """
    if not file_storage or not file_storage.filename:
        return None

    filename = secure_filename(file_storage.filename)
    ext = filename.rsplit(".", 1)[1].lower()
    unique_name = f"{uuid.uuid4().hex}.{ext}"

    target_dir = os.path.join(current_app.static_folder, UPLOAD_SUBDIR)
    os.makedirs(target_dir, exist_ok=True)
    target_path = os.path.join(target_dir, unique_name)

    file_storage.stream.seek(0)
    file_storage.save(target_path)

    return f"uploads/books/{unique_name}"


def delete_cover_image(relative_path: Optional[str]) -> None:
    """Safely delete a stored cover image file from static uploads if it exists."""
    if not relative_path:
        return
    normalized = relative_path.replace("\\", "/").lstrip("/")
    if not normalized.startswith("uploads/books/"):
        return

    abs_path = os.path.join(current_app.static_folder, *normalized.split("/"))
    if os.path.isfile(abs_path):
        try:
            os.remove(abs_path)
        except OSError:
            pass


def count_active_book_issues(book: Book) -> int:
    """
    Determine whether a book currently has active issued copies.

    Checks both the copy inventory invariant (`available_copies < total_copies`)
    and any present circulation table (`book_issues`, `issued_books`, etc.).
    """
    inventory_issued = book.issued_copies
    table_issued = 0

    inspector = inspect(db.engine)
    existing_tables = set(inspector.get_table_names())

    for table_name in CIRCULATION_TABLE_CANDIDATES:
        if table_name not in existing_tables:
            continue
        cols = {col["name"].lower() for col in inspector.get_columns(table_name)}
        if "book_id" not in cols:
            continue

        if "status" in cols:
            placeholders = ", ".join(f":st_{i}" for i in range(len(ACTIVE_ISSUE_STATUSES)))
            params: dict[str, Any] = {"book_id": book.id}
            for i, status_val in enumerate(ACTIVE_ISSUE_STATUSES):
                params[f"st_{i}"] = status_val
            sql = text(
                f"SELECT COUNT(*) FROM {table_name} "
                f"WHERE book_id = :book_id AND LOWER(status) IN ({placeholders})"
            )
            count = db.session.execute(sql, params).scalar() or 0
        elif "returned_at" in cols:
            sql = text(
                f"SELECT COUNT(*) FROM {table_name} "
                f"WHERE book_id = :book_id AND returned_at IS NULL"
            )
            count = db.session.execute(sql, {"book_id": book.id}).scalar() or 0
        else:
            sql = text(f"SELECT COUNT(*) FROM {table_name} WHERE book_id = :book_id")
            count = db.session.execute(sql, {"book_id": book.id}).scalar() or 0

        table_issued = max(table_issued, int(count))

    return max(inventory_issued, table_issued)
