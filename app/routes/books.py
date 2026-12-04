"""
Book & Category Management Routes (Phase 4).

Accessible to authenticated ADMIN and LIBRARIAN users via `@staff_required`.
Students and unauthenticated visitors are strictly blocked (403 Forbidden / login redirect).
"""

import re

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app import db
from app.forms.book import BookForm, CategoryForm
from app.models.activity_log import ActivityLog
from app.models.book import Book
from app.models.category import Category
from app.services.audit_service import record_activity
from app.services.notification_service import notify_students_about_new_book
from app.services.book_service import (
    count_active_book_issues,
    delete_cover_image,
    get_book_dashboard_stats,
    query_books,
    save_cover_image,
)
from app.utils.decorators import staff_required
from app.utils.security import is_safe_redirect_url


books_bp = Blueprint("books", __name__, url_prefix="/books")


def _normalize_isbn(raw_isbn: str) -> str:
    """Normalize ISBN string for storage and duplicate detection."""
    return re.sub(r"\s+", "", (raw_isbn or "").strip()).upper()


def _base_template_for_user() -> str:
    """Choose Admin or Librarian shell template based on current user role."""
    if current_user.is_authenticated and current_user.is_admin:
        return "admin/base_admin.html"
    return "librarian/base_librarian.html"


def _dashboard_url_for_user() -> str:
    """Return role-appropriate dashboard URL."""
    if current_user.is_authenticated and current_user.is_admin:
        return url_for("admin.dashboard")
    return url_for("librarian.dashboard")


def render_books_dashboard():
    """Shared Book Management Dashboard renderer (used by /books/ and /admin/books)."""
    search = request.args.get("q", "", type=str).strip()
    category_id = request.args.get("category", 0, type=int)
    availability = request.args.get("status", "", type=str).strip()
    year_from = request.args.get("year_from", type=int)
    year_to = request.args.get("year_to", type=int)
    sort_by = request.args.get("sort", "newest", type=str).strip().lower()
    page = request.args.get("page", 1, type=int) or 1
    per_page = request.args.get("per_page", 10, type=int) or 10
    per_page = max(5, min(per_page, 50))

    stats = get_book_dashboard_stats()
    pagination = query_books(
        search=search,
        category_id=category_id or None,
        availability=availability,
        year_from=year_from,
        year_to=year_to,
        sort_by=sort_by,
        page=max(1, page),
        per_page=per_page,
    )
    categories = Category.query.order_by(Category.name.asc()).all()

    return render_template(
        "books/index.html",
        base_template=_base_template_for_user(),
        dashboard_url=_dashboard_url_for_user(),
        user=current_user,
        active_page="books",
        stats=stats,
        books=pagination.items,
        pagination=pagination,
        categories=categories,
        search=search,
        selected_category=category_id,
        selected_status=availability,
        year_from=year_from,
        year_to=year_to,
        selected_sort=sort_by,
        per_page=per_page,
    )


def render_categories_page(redirect_endpoint: str = "books.manage_categories"):
    """Shared Category Management renderer & creator (used by /books/categories and /admin/categories)."""
    form = CategoryForm()
    if form.validate_on_submit():
        name = form.name.data.strip()
        description = (form.description.data or "").strip() or None
        category = Category(name=name, description=description)
        try:
            db.session.add(category)
            db.session.flush()
            record_activity(
                action=ActivityLog.ACTION_CATEGORY_CREATED,
                description=f"Created book category '{category.name}'.",
                user=current_user,
                status=ActivityLog.STATUS_SUCCESS,
                related_record_type="Category",
                related_record_id=category.id,
                commit=False,
            )
            db.session.commit()
            flash(f"Category '{category.name}' added successfully.", "success")
            return redirect(url_for(redirect_endpoint))
        except IntegrityError:
            db.session.rollback()
            flash("A category with that name already exists.", "danger")

    rows = (
        db.session.query(
            Category,
            func.count(Book.id).label("title_count"),
            func.coalesce(func.sum(Book.total_copies), 0).label("total_copies"),
        )
        .outerjoin(Book, Book.category_id == Category.id)
        .group_by(Category.id)
        .order_by(Category.name.asc())
        .all()
    )

    category_items = [
        {
            "category": cat,
            "title_count": int(title_count or 0),
            "total_copies": int(total_copies or 0),
        }
        for cat, title_count, total_copies in rows
    ]

    return render_template(
        "books/categories.html",
        base_template=_base_template_for_user(),
        dashboard_url=_dashboard_url_for_user(),
        user=current_user,
        active_page="categories",
        form=form,
        category_items=category_items,
        redirect_endpoint=redirect_endpoint,
    )


@books_bp.route("/")
@login_required
@staff_required
def manage_books():
    """Book Management Dashboard & Catalog Table."""
    return render_books_dashboard()


@books_bp.route("/api/suggestions")
@login_required
@staff_required
def staff_search_suggestions():
    """Autocomplete suggestions for Admin & Librarian book search."""
    from app.services.smart_search_service import get_search_suggestions

    prefix = request.args.get("q", "", type=str).strip()
    return jsonify({"status": "success", "suggestions": get_search_suggestions(prefix=prefix, limit=8)})


@books_bp.route("/add", methods=["GET", "POST"])
@login_required
@staff_required
def add_book():
    """Add a new book record to the library catalog."""
    form = BookForm()
    categories_exist = Category.query.count() > 0

    if form.validate_on_submit():
        cover_rel_path = None
        if form.cover_image.data and getattr(form.cover_image.data, "filename", ""):
            cover_rel_path = save_cover_image(form.cover_image.data)

        total_copies = int(form.total_copies.data)
        book = Book(
            title=form.title.data.strip(),
            isbn=_normalize_isbn(form.isbn.data),
            author=form.author.data.strip(),
            publisher=form.publisher.data.strip(),
            category_id=int(form.category_id.data),
            publication_year=int(form.publication_year.data),
            description=(form.description.data or "").strip() or None,
            cover_image=cover_rel_path,
            total_copies=total_copies,
            available_copies=total_copies,
        )

        try:
            db.session.add(book)
            db.session.flush()
            record_activity(
                action=ActivityLog.ACTION_BOOK_CREATED,
                description=(
                    f"Added book '{book.title}' (ISBN: {book.isbn}, "
                    f"Copies: {book.total_copies})."
                ),
                user=current_user,
                status=ActivityLog.STATUS_SUCCESS,
                related_record_type="Book",
                related_record_id=book.id,
                commit=False,
            )
            db.session.commit()
            notify_students_about_new_book(book, commit=True)
            flash(f"Book '{book.title}' added to the library catalog.", "success")
            return redirect(url_for("books.book_detail", book_id=book.id))
        except IntegrityError:
            db.session.rollback()
            delete_cover_image(cover_rel_path)
            flash("A book with this ISBN already exists.", "danger")
        except Exception:
            db.session.rollback()
            delete_cover_image(cover_rel_path)
            flash("Unable to save the book record. Please verify your inputs.", "danger")

    return render_template(
        "books/add.html",
        base_template=_base_template_for_user(),
        dashboard_url=_dashboard_url_for_user(),
        user=current_user,
        active_page="books",
        form=form,
        categories_exist=categories_exist,
    )


@books_bp.route("/<int:book_id>")
@login_required
@staff_required
def book_detail(book_id: int):
    """Display full metadata and live inventory status for a single book."""
    book = Book.query.get_or_404(book_id)
    active_issues = count_active_book_issues(book)
    return render_template(
        "books/detail.html",
        base_template=_base_template_for_user(),
        dashboard_url=_dashboard_url_for_user(),
        user=current_user,
        active_page="books",
        book=book,
        active_issues=active_issues,
    )


@books_bp.route("/<int:book_id>/edit", methods=["GET", "POST"])
@login_required
@staff_required
def edit_book(book_id: int):
    """Edit an existing book's metadata, inventory copies, or cover image."""
    book = Book.query.get_or_404(book_id)
    issued_count = count_active_book_issues(book)

    form = BookForm(
        book_id=book.id,
        issued_copies=issued_count,
        obj=book,
    )

    if form.validate_on_submit():
        new_cover_path = None
        old_cover_path = book.cover_image
        remove_cover = request.form.get("remove_cover") == "1"

        if form.cover_image.data and getattr(form.cover_image.data, "filename", ""):
            new_cover_path = save_cover_image(form.cover_image.data)

        new_total = int(form.total_copies.data)
        new_available = max(0, new_total - issued_count)

        book.title = form.title.data.strip()
        book.isbn = _normalize_isbn(form.isbn.data)
        book.author = form.author.data.strip()
        book.publisher = form.publisher.data.strip()
        book.category_id = int(form.category_id.data)
        book.publication_year = int(form.publication_year.data)
        book.description = (form.description.data or "").strip() or None
        book.total_copies = new_total
        book.available_copies = new_available

        if new_cover_path:
            book.cover_image = new_cover_path
        elif remove_cover:
            book.cover_image = None

        try:
            record_activity(
                action=ActivityLog.ACTION_BOOK_UPDATED,
                description=(
                    f"Updated book '{book.title}' (ISBN: {book.isbn}, "
                    f"Total copies: {book.total_copies}, Available: {book.available_copies})."
                ),
                user=current_user,
                status=ActivityLog.STATUS_SUCCESS,
                related_record_type="Book",
                related_record_id=book.id,
                commit=False,
            )
            db.session.commit()

            if new_cover_path and old_cover_path:
                delete_cover_image(old_cover_path)
            elif remove_cover and old_cover_path:
                delete_cover_image(old_cover_path)

            flash(f"Book '{book.title}' updated successfully.", "success")
            return redirect(url_for("books.book_detail", book_id=book.id))
        except IntegrityError:
            db.session.rollback()
            delete_cover_image(new_cover_path)
            flash("Another book with this ISBN already exists.", "danger")
        except Exception:
            db.session.rollback()
            delete_cover_image(new_cover_path)
            flash("Unable to update the book record. Please try again.", "danger")

    return render_template(
        "books/edit.html",
        base_template=_base_template_for_user(),
        dashboard_url=_dashboard_url_for_user(),
        user=current_user,
        active_page="books",
        form=form,
        book=book,
        issued_count=issued_count,
    )


@books_bp.route("/<int:book_id>/delete", methods=["POST"])
@login_required
@staff_required
def delete_book(book_id: int):
    """Delete a book record only if no copies are currently issued."""
    book = Book.query.get_or_404(book_id)
    active_issues = count_active_book_issues(book)

    if active_issues > 0:
        flash(
            f"Cannot delete '{book.title}': {active_issues} copy(ies) are currently issued.",
            "danger",
        )
        next_target = request.form.get("next", "").strip()
        if is_safe_redirect_url(
            next_target,
            host_url=request.host_url,
            allowed_prefixes=("/books", "/admin/books"),
        ):
            return redirect(next_target)
        return redirect(url_for("books.manage_books"))

    book_title = book.title
    book_isbn = book.isbn
    cover_to_remove = book.cover_image

    try:
        db.session.delete(book)
        record_activity(
            action=ActivityLog.ACTION_BOOK_DELETED,
            description=f"Deleted book '{book_title}' (ISBN: {book_isbn}) from catalog.",
            user=current_user,
            status=ActivityLog.STATUS_SUCCESS,
            related_record_type="Book",
            related_record_id=book_id,
            commit=False,
        )
        db.session.commit()
        delete_cover_image(cover_to_remove)
        flash(f"Book '{book_title}' removed from the catalog.", "success")
    except Exception:
        db.session.rollback()
        flash("Unable to delete this book because linked records depend on it.", "danger")

    next_target = request.form.get("next", "").strip()
    if next_target == "list_admin" and current_user.is_admin:
        return redirect(url_for("admin.manage_books"))
    return redirect(url_for("books.manage_books"))


@books_bp.route("/categories", methods=["GET", "POST"])
@login_required
@staff_required
def manage_categories():
    """Book Categories management page."""
    return render_categories_page(redirect_endpoint="books.manage_categories")


@books_bp.route("/categories/<int:cat_id>/edit", methods=["POST"])
@login_required
@staff_required
def edit_category(cat_id: int):
    """Update an existing book category's name and description."""
    category = Category.query.get_or_404(cat_id)
    form = CategoryForm(category_id=cat_id)

    redirect_target = (
        url_for("admin.manage_categories")
        if request.form.get("origin") == "admin" and current_user.is_admin
        else url_for("books.manage_categories")
    )

    if form.validate_on_submit():
        old_name = category.name
        category.name = form.name.data.strip()
        category.description = (form.description.data or "").strip() or None
        try:
            record_activity(
                action=ActivityLog.ACTION_CATEGORY_UPDATED,
                description=f"Updated category '{old_name}' to '{category.name}'.",
                user=current_user,
                status=ActivityLog.STATUS_SUCCESS,
                related_record_type="Category",
                related_record_id=category.id,
                commit=False,
            )
            db.session.commit()
            flash(f"Category '{category.name}' updated.", "success")
        except IntegrityError:
            db.session.rollback()
            flash("A category with that name already exists.", "danger")
    else:
        for errs in form.errors.values():
            for msg in errs:
                flash(msg, "danger")

    return redirect(redirect_target)


@books_bp.route("/categories/<int:cat_id>/delete", methods=["POST"])
@login_required
@staff_required
def delete_category(cat_id: int):
    """Delete a category only if zero books are assigned to it."""
    category = Category.query.get_or_404(cat_id)
    redirect_target = (
        url_for("admin.manage_categories")
        if request.form.get("origin") == "admin" and current_user.is_admin
        else url_for("books.manage_categories")
    )

    assigned_count = category.books.count()
    if assigned_count > 0:
        flash(
            f"Cannot delete category '{category.name}': {assigned_count} book(s) belong to it.",
            "danger",
        )
        return redirect(redirect_target)

    cat_name = category.name
    try:
        db.session.delete(category)
        record_activity(
            action=ActivityLog.ACTION_CATEGORY_DELETED,
            description=f"Deleted book category '{cat_name}'.",
            user=current_user,
            status=ActivityLog.STATUS_SUCCESS,
            related_record_type="Category",
            related_record_id=cat_id,
            commit=False,
        )
        db.session.commit()
        flash(f"Category '{cat_name}' deleted.", "success")
    except Exception:
        db.session.rollback()
        flash("Unable to delete this category.", "danger")

    return redirect(redirect_target)
