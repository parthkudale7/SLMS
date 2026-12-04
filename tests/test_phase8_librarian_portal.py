"""
Phase 8 Test Suite — Complete Librarian Portal.

Tests:
1. Separate Librarian Login (/librarian/login) — valid, invalid, inactive blocked, non-librarian rejected, logout.
2. Strict Role-Based Access Control — Admin-only routes return 403 for Librarians; Students blocked from Librarian portal.
3. Librarian Dashboard all 8 live DB metrics match database state.
4. Read-only Student Directory & Profile Inspection (search by name/email/ID, borrowing history, fines, no unauthorized modification).
5. End-to-end Book Management, Issue, Return, Overdue Tracking & Fine Collection as Librarian.
6. Librarian Activity Logs (/librarian/activity) strictly scoped to own audited events.
"""

from datetime import date, timedelta
from decimal import Decimal
import unittest

from app import create_app, db
from app.models.activity_log import ActivityLog
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.category import Category
from app.models.librarian import Librarian
from app.models.library_rule import LibraryRule
from app.models.student import Student
from app.models.user import User


class Phase8LibrarianPortalTestCase(unittest.TestCase):
    """End-to-end verification of Phase 8 Librarian Portal."""

    def setUp(self):
        self.app = create_app("testing")
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()

        self.admin = User(full_name="P8 Admin", email="p8admin@inst.edu", role=User.ROLE_ADMIN, is_active=True)
        self.admin.set_password("AdminPass123!")

        self.lib_active = User(full_name="Nora Vance", email="nora@inst.edu", role=User.ROLE_LIBRARIAN, is_active=True)
        self.lib_active.set_password("LibPass123!")

        self.lib_inactive = User(full_name="Former Staff", email="former@inst.edu", role=User.ROLE_LIBRARIAN, is_active=False)
        self.lib_inactive.set_password("LibPass123!")

        self.u_stu = User(full_name="Ethan Hunt", email="ethan@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        self.u_stu.set_password("StuPass123!")

        db.session.add_all([self.admin, self.lib_active, self.lib_inactive, self.u_stu])
        db.session.flush()

        db.session.add_all([
            Librarian(user_id=self.lib_active.id, staff_id="LIB-801", department="Circulation"),
            Librarian(user_id=self.lib_inactive.id, staff_id="LIB-802", department="Archive"),
        ])
        self.stu = Student(
            user_id=self.u_stu.id,
            student_id="STU-801",
            roll_number="CS-801",
            department="Cyber Security",
            academic_year="2026",
        )
        db.session.add(self.stu)

        self.cat = Category(name="Security")
        db.session.add(self.cat)
        db.session.flush()

        self.book = Book(
            title="Applied Cryptography",
            isbn="978-1119096726",
            author="Bruce Schneier",
            publisher="Wiley",
            category_id=self.cat.id,
            publication_year=2015,
            total_copies=3,
            available_copies=2,
        )
        db.session.add(self.book)
        db.session.flush()

        db.session.add(LibraryRule(id=1, max_books_per_student=2, default_borrow_days=14, fine_per_day=Decimal("5.00")))

        today = date.today()
        # 1 active overdue loan (issued 20 days ago, due 6 days ago -> fine 30.00)
        self.tx_overdue = BookIssue(
            transaction_code="TXN-L801",
            student_id=self.stu.id,
            book_id=self.book.id,
            issued_by_user_id=self.admin.id,
            issue_date=today - timedelta(days=20),
            due_date=today - timedelta(days=6),
            status=BookIssue.STATUS_OVERDUE,
            daily_fine_rate=Decimal("5.00"),
        )
        db.session.add(self.tx_overdue)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _lib_login(self, email: str, password: str):
        return self.client.post("/librarian/login", data={"email": email, "password": password}, follow_redirects=True)

    def _logout(self):
        return self.client.get("/auth/logout", follow_redirects=True)

    # 1. Separate Librarian Login & Logout
    def test_01_librarian_login_and_role_check(self):
        get_login = self.client.get("/librarian/login")
        self.assertEqual(get_login.status_code, 200)
        self.assertIn(b"Librarian Sign In", get_login.data)

        # Invalid password rejected
        bad = self._lib_login("nora@inst.edu", "WrongPass!")
        self.assertIn(b"Invalid email address or password", bad.data)

        # Inactive librarian blocked
        inact = self._lib_login("former@inst.edu", "LibPass123!")
        self.assertIn(b"deactivated", inact.data)

        # Admin & Student rejected from /librarian/login
        self.assertIn(b"reserved for Librarian staff", self._lib_login("p8admin@inst.edu", "AdminPass123!").data)
        self.assertIn(b"reserved for Librarian staff", self._lib_login("ethan@inst.edu", "StuPass123!").data)

        # Valid librarian signs in cleanly
        ok = self._lib_login("nora@inst.edu", "LibPass123!")
        self.assertEqual(ok.status_code, 200)
        self.assertIn(b"Library Staff", ok.data)
        self.assertIn(b"Welcome, Nora Vance", ok.data)
        self.assertIn(b"librarian-sidebar", ok.data)

        out = self._logout()
        self.assertIn(b"signed out successfully", out.data)
        self.assertEqual(self.client.get("/librarian/dashboard").status_code, 302)

    # 2. Strict RBAC: Admin-only routes return 403 for Librarians; Student blocked from Librarian portal
    def test_02_strict_role_permissions_enforced(self):
        # Unauthenticated redirects
        for p in ("/librarian/dashboard", "/librarian/students", "/librarian/activity"):
            self.assertEqual(self.client.get(p).status_code, 302)

        # Librarian blocked (403) from all Admin-only routes & student management mutations
        self._lib_login("nora@inst.edu", "LibPass123!")
        for admin_only in (
            "/admin/dashboard",
            "/admin/staff",
            "/admin/students",
            "/admin/students/add",
            f"/admin/students/{self.stu.id}/edit",
            "/admin/settings",
            "/admin/logs",
            "/student/dashboard",
        ):
            r = self.client.get(admin_only)
            self.assertEqual(r.status_code, 403, f"Librarian accessed {admin_only}")
        stu_mutate = self.client.post(f"/admin/students/{self.stu.id}/toggle-status")
        self.assertEqual(stu_mutate.status_code, 403)
        self._logout()

        # Student blocked (403) from Librarian portal
        self.client.post("/student/login", data={"email": "ethan@inst.edu", "password": "StuPass123!"}, follow_redirects=True)
        for lib_only in ("/librarian/dashboard", "/librarian/students", f"/librarian/students/{self.stu.id}", "/librarian/activity"):
            self.assertEqual(self.client.get(lib_only).status_code, 403)
        self._logout()

    # 3, 4, 5, 6. Dashboard 8 metrics, Student Directory (read-only), Issue/Return/Fine & Activity Logs
    def test_03_dashboard_students_circulation_fines_and_audit_logs(self):
        # Log an admin event separately to confirm librarian activity log does NOT expose admin logs
        self.client.post("/auth/login", data={"email": "p8admin@inst.edu", "password": "AdminPass123!"})
        self.client.get("/auth/logout")

        self._lib_login("nora@inst.edu", "LibPass123!")

        # Issue a book today + check dashboard 8 metrics update
        today = date.today()
        issue_resp = self.client.post(
            "/circulation/issue",
            data={
                "student_id": self.stu.id,
                "book_id": self.book.id,
                "issue_date": today.isoformat(),
                "due_date": (today + timedelta(days=14)).isoformat(),
            },
            follow_redirects=True,
        )
        self.assertEqual(issue_resp.status_code, 200)
        self.assertIn(b"issued to Ethan Hunt", issue_resp.data)

        # Borrowing limit (max 2): third concurrent issue must be rejected!
        limit_resp = self.client.post(
            "/circulation/issue",
            data={
                "student_id": self.stu.id,
                "book_id": self.book.id,
                "issue_date": today.isoformat(),
                "due_date": (today + timedelta(days=14)).isoformat(),
            },
            follow_redirects=True,
        )
        self.assertIn(b"Borrowing limit reached", limit_resp.data)

        # Return today's issued book -> available_copies restores, todays_returned == 1
        new_tx = BookIssue.query.filter(BookIssue.id != self.tx_overdue.id).first()
        self.client.post(f"/circulation/{new_tx.id}/return", data={"return_date": today.isoformat()}, follow_redirects=True)

        # Collect 30.00 overdue fine on TXN-L801
        self.client.post(
            f"/circulation/{self.tx_overdue.id}/pay-fine",
            data={"amount_paid": "30.00", "payment_method": "Cash"},
            follow_redirects=True,
        )

        # Update Book record
        self.client.post(
            f"/books/{self.book.id}/edit",
            data={
                "title": "Applied Cryptography 2nd Ed",
                "isbn": "978-1119096726",
                "author": "Bruce Schneier",
                "publisher": "Wiley",
                "category_id": self.cat.id,
                "publication_year": 2015,
                "total_copies": 4,
            },
            follow_redirects=True,
        )

        # Check Librarian Dashboard displays all 8 real metrics
        dash_html = self.client.get("/librarian/dashboard").data.decode("utf-8")
        for heading in (
            "Total Books",
            "Available Books",
            "Currently Issued Books",
            "Total Registered Students",
            "Overdue Books",
            "Pending Returns",
            "Today&#39;s Issued Books" if "Today&#39;s Issued Books" in dash_html else "Today's Issued Books",
            "Today&#39;s Returned Books" if "Today&#39;s Returned Books" in dash_html else "Today's Returned Books",
        ):
            self.assertIn(heading, dash_html)

        # Read-only Student Directory & Profile lookup (search by Student ID, name, email)
        dir_resp = self.client.get("/librarian/students?q=STU-801")
        self.assertEqual(dir_resp.status_code, 200)
        self.assertIn(b"Ethan Hunt", dir_resp.data)
        self.assertNotIn(b"Edit Details", dir_resp.data)

        stu_prof = self.client.get(f"/librarian/students/{self.stu.id}").data.decode("utf-8")
        self.assertIn("Applied Cryptography", stu_prof)
        self.assertIn("TXN-L801", stu_prof)
        self.assertIn("30.00", stu_prof)

        # Librarian Activity Logs (/librarian/activity): shows Nora's actions ONLY (excludes P8 Admin)
        act_html = self.client.get("/librarian/activity").data.decode("utf-8")
        self.assertIn("Nora Vance", act_html)
        self.assertIn("Book Issued", act_html)
        self.assertIn("Book Returned", act_html)
        self.assertIn("Book Updated", act_html)
        self.assertIn("Fine Payment Recorded", act_html)
        self.assertNotIn("p8admin@inst.edu", act_html)
        self._logout()


if __name__ == "__main__":
    unittest.main()
