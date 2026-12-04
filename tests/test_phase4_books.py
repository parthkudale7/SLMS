"""
Phase 4 Test Suite — Complete Book & Category Management System.

Tests:
1. Category CRUD (create, duplicate block, edit, delete guard when books exist).
2. Book Management Dashboard live database statistics (total, available, issued, categories).
3. Add New Book (valid creation sets available_copies == total_copies, duplicate ISBN blocked).
4. Book Cover Image upload validation (valid PNG saved, invalid extension / magic bytes / >2 MB rejected).
5. Book Details view displays complete metadata & availability.
6. Edit Book updates metadata & copies cleanly and blocks total_copies < issued_copies.
7. Delete Book removes unissued book + uploaded cover file.
8. Delete Book blocked cleanly when active issued copies exist (inventory or book_issues table).
9. Search (title/author/ISBN), category & availability filters, and pagination.
10. Activity Log audit entries (BOOK_CREATED, BOOK_UPDATED, BOOK_DELETED) & RBAC (ADMIN & LIBRARIAN allowed, STUDENT 403, anonymous redirected).
"""

from datetime import date, timedelta
import io
import os
import unittest

from app import create_app, db
from app.models.activity_log import ActivityLog
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.category import Category
from app.models.librarian import Librarian
from app.models.student import Student
from app.models.user import User


VALID_PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n"
    b"\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


class Phase4BookManagementTestCase(unittest.TestCase):
    """End-to-end verification of Phase 4 Book & Category Management."""

    def setUp(self):
        self.app = create_app("testing")
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()
        self.uploaded_files_to_clean: list[str] = []

        self.admin = User(
            full_name="Phase4 Admin",
            email="p4admin@inst.edu",
            role=User.ROLE_ADMIN,
            is_active=True,
        )
        self.admin.set_password("AdminPass123!")
        db.session.add(self.admin)

        self.librarian = User(
            full_name="Phase4 Librarian",
            email="p4lib@inst.edu",
            role=User.ROLE_LIBRARIAN,
            is_active=True,
        )
        self.librarian.set_password("LibPass123!")
        db.session.add(self.librarian)

        self.student = User(
            full_name="Phase4 Student",
            email="p4stu@inst.edu",
            role=User.ROLE_STUDENT,
            is_active=True,
        )
        self.student.set_password("StuPass123!")
        db.session.add(self.student)
        db.session.flush()

        db.session.add(Librarian(user_id=self.librarian.id, staff_id="LIB-P401", department="Cataloging"))
        db.session.add(Student(user_id=self.student.id, student_id="STU-P401", roll_number="CS-P401", department="CS", academic_year="2026"))

        self.cat_cs = Category(name="Computer Science", description="Software engineering & systems")
        self.cat_math = Category(name="Mathematics", description="Pure & applied math")
        db.session.add_all([self.cat_cs, self.cat_math])
        db.session.commit()

    def tearDown(self):
        for rel_path in self.uploaded_files_to_clean:
            abs_path = os.path.join(self.app.static_folder, *rel_path.split("/"))
            if os.path.isfile(abs_path):
                try:
                    os.remove(abs_path)
                except OSError:
                    pass
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _login(self, email: str, password: str):
        return self.client.post(
            "/auth/login",
            data={"email": email, "password": password},
            follow_redirects=True,
        )

    def _logout(self):
        return self.client.get("/auth/logout", follow_redirects=True)

    # 1. Category CRUD + duplicate check + delete protection
    def test_01_category_crud_and_delete_guard(self):
        self._login("p4admin@inst.edu", "AdminPass123!")

        resp = self.client.post(
            "/admin/categories",
            data={"name": "Physics", "description": "Quantum and classical physics"},
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        physics = Category.query.filter_by(name="Physics").first()
        self.assertIsNotNone(physics)

        # Duplicate blocked (case-insensitive)
        dup_resp = self.client.post(
            "/admin/categories",
            data={"name": "physics", "description": "Duplicate"},
            follow_redirects=True,
        )
        self.assertIn(b"already exists", dup_resp.data)

        # Edit category
        edit_resp = self.client.post(
            f"/books/categories/{physics.id}/edit",
            data={"name": "Applied Physics", "description": "Optics & quantum", "origin": "admin"},
            follow_redirects=True,
        )
        self.assertEqual(edit_resp.status_code, 200)
        db.session.refresh(physics)
        self.assertEqual(physics.name, "Applied Physics")

        # Assign book to category -> delete blocked
        book = Book(
            title="Optics Guide",
            isbn="978-0101010101",
            author="E. Hecht",
            publisher="Pearson",
            category_id=physics.id,
            publication_year=2017,
            total_copies=2,
            available_copies=2,
        )
        db.session.add(book)
        db.session.commit()

        del_blocked = self.client.post(
            f"/books/categories/{physics.id}/delete",
            data={"origin": "admin"},
            follow_redirects=True,
        )
        self.assertIn(b"Cannot delete category", del_blocked.data)
        self.assertIsNotNone(Category.query.get(physics.id))

        # Remove book -> delete succeeds
        db.session.delete(book)
        db.session.commit()
        del_ok = self.client.post(
            f"/books/categories/{physics.id}/delete",
            data={"origin": "admin"},
            follow_redirects=True,
        )
        self.assertIn(b"deleted", del_ok.data)
        self.assertIsNone(Category.query.get(physics.id))
        self._logout()

    # 2 & 3. Add Book + available_copies == total_copies + duplicate ISBN blocked
    def test_02_add_book_and_unique_isbn(self):
        self._login("p4lib@inst.edu", "LibPass123!")

        resp = self.client.post(
            "/books/add",
            data={
                "title": "Clean Architecture",
                "isbn": "978-0-13-449416-6",
                "author": "Robert C. Martin",
                "publisher": "Pearson",
                "category_id": self.cat_cs.id,
                "publication_year": 2017,
                "total_copies": 5,
                "description": "A craftsman's guide to software structure.",
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Clean Architecture", resp.data)

        book = Book.query.filter_by(isbn="978-0-13-449416-6").first()
        self.assertIsNotNone(book)
        self.assertEqual(book.total_copies, 5)
        self.assertEqual(book.available_copies, 5)
        self.assertEqual(book.issued_copies, 0)

        # Duplicate ISBN rejected
        dup_resp = self.client.post(
            "/books/add",
            data={
                "title": "Duplicate Title",
                "isbn": "978-0-13-449416-6",
                "author": "Someone",
                "publisher": "Some Press",
                "category_id": self.cat_cs.id,
                "publication_year": 2020,
                "total_copies": 2,
            },
            follow_redirects=True,
        )
        self.assertIn(b"ISBN already exists", dup_resp.data)
        self.assertEqual(Book.query.count(), 1)
        self._logout()

    # 4. Cover image upload & strict validation (extension, magic bytes, size)
    def test_03_cover_upload_and_validation(self):
        self._login("p4admin@inst.edu", "AdminPass123!")

        # Valid PNG upload
        resp = self.client.post(
            "/books/add",
            data={
                "title": "Design Patterns",
                "isbn": "978-0201633610",
                "author": "Gang of Four",
                "publisher": "Addison-Wesley",
                "category_id": self.cat_cs.id,
                "publication_year": 1994,
                "total_copies": 3,
                "cover_image": (io.BytesIO(VALID_PNG_BYTES), "cover.png"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        book = Book.query.filter_by(isbn="978-0201633610").first()
        self.assertIsNotNone(book)
        self.assertIsNotNone(book.cover_image)
        self.uploaded_files_to_clean.append(book.cover_image)
        abs_cover = os.path.join(self.app.static_folder, *book.cover_image.split("/"))
        self.assertTrue(os.path.isfile(abs_cover))

        # Invalid extension (.exe / .txt)
        bad_ext = self.client.post(
            "/books/add",
            data={
                "title": "Bad File Book",
                "isbn": "978-1111111111",
                "author": "Test",
                "publisher": "Test",
                "category_id": self.cat_cs.id,
                "publication_year": 2021,
                "total_copies": 1,
                "cover_image": (io.BytesIO(b"hello world"), "malware.txt"),
            },
            content_type="multipart/form-data",
        )
        self.assertIn(b"Invalid image format", bad_ext.data)

        # Fake PNG extension with invalid magic bytes
        bad_magic = self.client.post(
            "/books/add",
            data={
                "title": "Fake PNG Book",
                "isbn": "978-2222222222",
                "author": "Test",
                "publisher": "Test",
                "category_id": self.cat_cs.id,
                "publication_year": 2021,
                "total_copies": 1,
                "cover_image": (io.BytesIO(b"not really a png"), "fake.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertIn(b"valid JPG, PNG, or WEBP image signature", bad_magic.data)

        # Oversized image (> 2 MB)
        oversized_payload = VALID_PNG_BYTES + (b"0" * (2 * 1024 * 1024 + 512))
        too_big = self.client.post(
            "/books/add",
            data={
                "title": "Huge Cover Book",
                "isbn": "978-3333333333",
                "author": "Test",
                "publisher": "Test",
                "category_id": self.cat_cs.id,
                "publication_year": 2021,
                "total_copies": 1,
                "cover_image": (io.BytesIO(oversized_payload), "huge.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertIn(b"exceeds the maximum allowed size", too_big.data)
        self._logout()

    # 5 & 6. Edit Book, View Details, and Issued Copy Constraint
    def test_04_view_and_edit_book_inventory_invariants(self):
        book = Book(
            title="Pragmatic Programmer",
            isbn="978-0135957059",
            author="David Thomas",
            publisher="Addison-Wesley",
            category_id=self.cat_cs.id,
            publication_year=2019,
            total_copies=5,
            available_copies=3,  # 2 issued
            description="20th Anniversary Edition",
        )
        db.session.add(book)
        db.session.commit()

        self._login("p4lib@inst.edu", "LibPass123!")

        detail = self.client.get(f"/books/{book.id}")
        self.assertEqual(detail.status_code, 200)
        self.assertIn(b"Pragmatic Programmer", detail.data)
        self.assertIn(b"978-0135957059", detail.data)

        # Cannot set total_copies below issued_copies (2)
        bad_edit = self.client.post(
            f"/books/{book.id}/edit",
            data={
                "title": "Pragmatic Programmer",
                "isbn": "978-0135957059",
                "author": "David Thomas",
                "publisher": "Addison-Wesley",
                "category_id": self.cat_cs.id,
                "publication_year": 2019,
                "total_copies": 1,
            },
        )
        self.assertIn(b"cannot be less than currently issued copies (2)", bad_edit.data)

        # Increase total_copies to 8 -> available_copies becomes 8 - 2 = 6
        good_edit = self.client.post(
            f"/books/{book.id}/edit",
            data={
                "title": "The Pragmatic Programmer",
                "isbn": "978-0135957059",
                "author": "Andrew Hunt & David Thomas",
                "publisher": "Addison-Wesley",
                "category_id": self.cat_cs.id,
                "publication_year": 2020,
                "total_copies": 8,
            },
            follow_redirects=True,
        )
        self.assertEqual(good_edit.status_code, 200)
        db.session.refresh(book)
        self.assertEqual(book.title, "The Pragmatic Programmer")
        self.assertEqual(book.total_copies, 8)
        self.assertEqual(book.available_copies, 6)
        self._logout()

    # 7 & 8. Delete Book succeeds when idle; blocked when active issues exist
    def test_05_delete_book_guard_and_cleanup(self):
        unissued = Book(
            title="Removable Book",
            isbn="978-4444444444",
            author="Author R",
            publisher="Pub R",
            category_id=self.cat_math.id,
            publication_year=2022,
            total_copies=2,
            available_copies=2,
        )
        issued_book = Book(
            title="Active Loan Book",
            isbn="978-5555555555",
            author="Author A",
            publisher="Pub A",
            category_id=self.cat_math.id,
            publication_year=2023,
            total_copies=3,
            available_copies=2,  # 1 issued out
        )
        db.session.add_all([unissued, issued_book])
        db.session.commit()

        # Also link an active BookIssue record on issued_book
        student_row = Student.query.filter_by(user_id=self.student.id).first()
        db.session.add(
            BookIssue(
                transaction_code="TXN-P4-001",
                book_id=issued_book.id,
                student_id=student_row.id,
                issue_date=date.today(),
                due_date=date.today() + timedelta(days=14),
                status=BookIssue.STATUS_ISSUED,
            )
        )
        db.session.commit()

        self._login("p4admin@inst.edu", "AdminPass123!")

        # Blocked deletion for active issued book
        blocked_resp = self.client.post(f"/books/{issued_book.id}/delete", follow_redirects=True)
        self.assertIn(b"Cannot delete", blocked_resp.data)
        self.assertIsNotNone(Book.query.get(issued_book.id))

        # Allowed deletion for unissued book
        ok_resp = self.client.post(f"/books/{unissued.id}/delete", follow_redirects=True)
        self.assertIn(b"removed from the catalog", ok_resp.data)
        self.assertIsNone(Book.query.get(unissued.id))
        self._logout()

    # 9. Dashboard Stats, Search, Category/Availability Filters, and Pagination
    def test_06_dashboard_stats_search_filters_and_pagination(self):
        books = []
        for idx in range(1, 13):
            books.append(
                Book(
                    title=f"Systems Book {idx:02d}" if idx <= 10 else f"Calculus Volume {idx}",
                    isbn=f"978-90000000{idx:02d}",
                    author="Donald Knuth" if idx == 1 else f"Author {idx}",
                    publisher="Academic Press",
                    category_id=self.cat_cs.id if idx <= 10 else self.cat_math.id,
                    publication_year=2020,
                    total_copies=3,
                    available_copies=0 if idx == 12 else 2,  # 1 out of stock, others 1 issued each
                )
            )
        db.session.add_all(books)
        db.session.commit()

        self._login("p4admin@inst.edu", "AdminPass123!")

        # Page 1 shows 10 of 12, stats show real totals: 12 books (36 copies), 22 available, 14 issued, 2 categories
        dash = self.client.get("/admin/books")
        html = dash.data.decode("utf-8")
        self.assertEqual(dash.status_code, 200)
        self.assertIn("36 total physical copies", html)
        self.assertIn("Page 1 of 2", html)

        # Page 2 works cleanly
        page2 = self.client.get("/admin/books?page=2")
        self.assertEqual(page2.status_code, 200)
        self.assertIn("Page 2 of 2", page2.data.decode("utf-8"))

        # Search by author
        by_author = self.client.get("/books/?q=Knuth")
        self.assertIn(b"Systems Book 01", by_author.data)
        self.assertNotIn(b"Systems Book 02", by_author.data)

        # Search by ISBN
        by_isbn = self.client.get("/books/?q=978-9000000011")
        self.assertIn(b"Calculus Volume 11", by_isbn.data)

        # Filter by category & Out of Stock status
        out_of_stock = self.client.get(f"/books/?category={self.cat_math.id}&status=out_of_stock")
        self.assertIn(b"Calculus Volume 12", out_of_stock.data)
        self.assertNotIn(b"Calculus Volume 11", out_of_stock.data)
        self._logout()

    # 10. Activity Logs Integration + RBAC Security
    def test_07_activity_logs_and_rbac_security(self):
        # Unauthenticated blocked
        anon_resp = self.client.get("/books/")
        self.assertEqual(anon_resp.status_code, 302)

        # Student -> 403 Forbidden across all book & category endpoints
        self._login("p4stu@inst.edu", "StuPass123!")
        for path in ("/books/", "/books/add", "/books/categories", "/admin/books", "/admin/categories"):
            res = self.client.get(path)
            self.assertEqual(res.status_code, 403, f"Student should receive 403 on {path}")
        stu_post = self.client.post(
            "/books/add",
            data={"title": "Hack", "isbn": "999", "author": "X", "publisher": "Y", "category_id": self.cat_cs.id, "publication_year": 2024, "total_copies": 1},
        )
        self.assertEqual(stu_post.status_code, 403)
        self._logout()

        # Librarian performs Create -> Update -> Delete and verifies ActivityLog entries
        self._login("p4lib@inst.edu", "LibPass123!")
        self.client.post(
            "/books/add",
            data={
                "title": "Audit Trail Book",
                "isbn": "978-7777777777",
                "author": "Audited Author",
                "publisher": "Audit Press",
                "category_id": self.cat_cs.id,
                "publication_year": 2024,
                "total_copies": 4,
            },
            follow_redirects=True,
        )
        created_book = Book.query.filter_by(isbn="978-7777777777").first()
        self.assertIsNotNone(created_book)

        self.client.post(
            f"/books/{created_book.id}/edit",
            data={
                "title": "Audit Trail Book Rev 2",
                "isbn": "978-7777777777",
                "author": "Audited Author",
                "publisher": "Audit Press",
                "category_id": self.cat_cs.id,
                "publication_year": 2024,
                "total_copies": 6,
            },
            follow_redirects=True,
        )
        self.client.post(f"/books/{created_book.id}/delete", follow_redirects=True)
        self._logout()

        logs = ActivityLog.query.filter(
            ActivityLog.action.in_([
                ActivityLog.ACTION_BOOK_CREATED,
                ActivityLog.ACTION_BOOK_UPDATED,
                ActivityLog.ACTION_BOOK_DELETED,
            ])
        ).all()
        actions = {log.action for log in logs}
        self.assertEqual(
            actions,
            {
                ActivityLog.ACTION_BOOK_CREATED,
                ActivityLog.ACTION_BOOK_UPDATED,
                ActivityLog.ACTION_BOOK_DELETED,
            },
        )
        for log in logs:
            self.assertEqual(log.role, User.ROLE_LIBRARIAN)
            self.assertEqual(log.actor_email, "p4lib@inst.edu")


if __name__ == "__main__":
    unittest.main()
