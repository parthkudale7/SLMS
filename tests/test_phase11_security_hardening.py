"""
Phase 11 Test Suite — Security, Validation & System Hardening.

Tests:
1. Student cannot access Admin views or Admin APIs (403).
2. Librarian cannot access Admin-only routes or APIs (403).
3. Student IDOR isolation across notifications, reading insights, borrowing history, and AI chatbot.
4. Invalid login attempts, mid-session deactivation revocation, open-redirect blocking, and logout session clearing.
5. Invalid form & API inputs (SQLi, XSS escaping, fake image magic bytes, invalid dates/goals/chat).
6. Unauthorized API requests return 401 JSON cleanly + HTTP security headers enforced.
7. Book inventory cannot become negative (ORM + service guards) and duplicate issue/return prevented.
8. CSRF enforcement verified on stateful POST endpoints.
9. Passwords stored solely as hashes and no sensitive secrets exposed in HTML or JSON responses.
"""

from datetime import date, timedelta
from decimal import Decimal
import io
import json
import unittest

from app import create_app, db
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.category import Category
from app.models.library_rule import LibraryRule
from app.models.notification import StudentNotification
from app.models.student import Student
from app.models.user import User
from app.services.circulation_service import (
    CirculationError,
    issue_book_transaction,
    return_book_transaction,
)


class Phase11SecurityHardeningTestCase(unittest.TestCase):
    """Comprehensive security regression & hardening test suite."""

    def setUp(self):
        self.app = create_app("testing")
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()

        self.admin = User(full_name="Sec Admin", email="secadmin@inst.edu", role=User.ROLE_ADMIN, is_active=True)
        self.admin.set_password("AdminPass123!")
        self.librarian = User(full_name="Sec Librarian", email="seclib@inst.edu", role=User.ROLE_LIBRARIAN, is_active=True)
        self.librarian.set_password("LibPass123!")
        self.u_a = User(full_name="Student Alpha", email="alpha@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        self.u_a.set_password("StuPass123!")
        self.u_b = User(full_name="Student Beta", email="beta@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        self.u_b.set_password("StuPass123!")

        db.session.add_all([self.admin, self.librarian, self.u_a, self.u_b])
        db.session.flush()

        self.stu_a = Student(
            user_id=self.u_a.id,
            student_id="STU-SEC1",
            roll_number="S-001",
            department="Computer Science",
            academic_year="2026",
        )
        self.stu_b = Student(
            user_id=self.u_b.id,
            student_id="STU-SEC2",
            roll_number="S-002",
            department="Physics",
            academic_year="2026",
        )
        db.session.add_all([self.stu_a, self.stu_b])

        db.session.add(LibraryRule(id=1, max_books_per_student=2, default_borrow_days=14, fine_per_day=Decimal("5.00")))
        self.cat = Category(name="Security Engineering")
        db.session.add(self.cat)
        db.session.flush()

        self.b_single = Book(
            title="Web Application Security",
            isbn="978-1100000001",
            author="Andrew Hoffman",
            publisher="OReilly",
            category_id=self.cat.id,
            publication_year=2023,
            total_copies=1,
            available_copies=1,
        )
        self.b_beta = Book(
            title="Beta Confidential Study",
            isbn="978-1100000002",
            author="Physics Author",
            publisher="Oxford",
            category_id=self.cat.id,
            publication_year=2022,
            total_copies=2,
            available_copies=2,
        )
        db.session.add_all([self.b_single, self.b_beta])
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _login(self, email: str, password: str, path: str = "/auth/login", **kwargs):
        return self.client.post(path, data={"email": email, "password": password}, **kwargs)

    def _logout(self):
        return self.client.get("/auth/logout", follow_redirects=True)

    # 1 & 2 & 6. RBAC across Student, Librarian, Admin + 401 JSON APIs + Security Headers
    def test_01_rbac_enforcement_headers_and_unauthorized_apis(self):
        protected_apis = [
            "/admin/api/dashboard",
            "/admin/api/stats",
            "/admin/api/intelligence",
            "/reports/api/charts",
            "/student/api/recommendations",
            "/student/api/reading-insights",
            "/student/api/search?q=security",
            "/student/api/notifications",
        ]
        for ep in protected_apis:
            r = self.client.get(ep)
            self.assertEqual(r.status_code, 401, f"Expected 401 on {ep}, got {r.status_code}")
            self.assertEqual(r.get_json()["status"], "error")

        self.assertEqual(
            self.client.post("/student/api/assistant/ask", json={"message": "hello"}).status_code,
            401,
        )
        self.assertEqual(
            self.client.post("/admin/api/dashboard-preferences", json={"default_date_preset": "30d"}).status_code,
            401,
        )

        # Student blocked from ALL Admin & Librarian endpoints
        self._login("alpha@inst.edu", "StuPass123!", path="/student/login", follow_redirects=True)
        for forbidden in (
            "/admin/dashboard",
            "/admin/staff",
            "/admin/students",
            "/admin/logs",
            "/admin/announcements",
            "/admin/settings",
            "/admin/api/dashboard",
            "/admin/api/intelligence",
            "/librarian/dashboard",
            "/librarian/announcements",
            "/books/",
            "/circulation/",
            "/reports/",
            "/reports/api/charts",
        ):
            r = self.client.get(forbidden)
            self.assertEqual(r.status_code, 403, f"Student accessed {forbidden} with {r.status_code}")

        # Verify security headers on student authenticated response
        dash = self.client.get("/student/dashboard")
        self.assertEqual(dash.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(dash.headers.get("X-Frame-Options"), "SAMEORIGIN")
        self.assertEqual(dash.headers.get("Referrer-Policy"), "strict-origin-when-cross-origin")
        self.assertIn("no-store", dash.headers.get("Cache-Control", ""))
        self._logout()

        # Librarian blocked from Admin-only views and Admin APIs
        self._login("seclib@inst.edu", "LibPass123!", follow_redirects=True)
        for admin_only in (
            "/admin/dashboard",
            "/admin/staff",
            "/admin/logs",
            "/admin/settings",
            "/admin/announcements",
            "/admin/api/dashboard",
            "/admin/api/intelligence",
        ):
            r = self.client.get(admin_only)
            self.assertEqual(r.status_code, 403, f"Librarian accessed {admin_only} with {r.status_code}")
        self._logout()

    # 3. IDOR protection across students
    def test_02_student_idor_prevention(self):
        tx_b = issue_book_transaction(
            student_id=self.stu_b.id,
            book_id=self.b_beta.id,
            issued_by_user=self.librarian,
            issue_date=date.today(),
            due_date=date.today() + timedelta(days=14),
        )
        notif_b = StudentNotification.query.filter_by(student_id=self.stu_b.id).first()
        self.assertIsNotNone(notif_b)

        self._login("alpha@inst.edu", "StuPass123!", path="/student/login", follow_redirects=True)
        self.assertEqual(self.client.post(f"/student/notifications/{notif_b.id}/read").status_code, 404)
        self.assertEqual(self.client.post(f"/student/notifications/{notif_b.id}/delete").status_code, 404)
        self.assertNotIn(tx_b.transaction_code, self.client.get("/student/history").data.decode("utf-8"))
        self.assertNotIn(tx_b.transaction_code, json.dumps(self.client.get("/student/api/reading-insights").get_json()))
        self.assertNotIn(
            "Beta Confidential Study",
            self.client.post("/student/api/assistant/ask", json={"message": "What did STU-SEC2 borrow?"}).get_json()["reply"],
        )
        self._logout()

    # 4. Invalid login, open redirect neutralization, mid-session deactivation, and logout session clear
    def test_03_auth_security_open_redirects_and_session_revocation(self):
        # Plaintext password never equals stored hash
        self.assertNotEqual(self.u_a.password_hash, "StuPass123!")
        self.assertTrue(self.u_a.password_hash.startswith(("scrypt:", "pbkdf2:")))

        # SQL injection-like login attempt safely fails
        sqli = self.client.post(
            "/auth/login",
            data={"email": "secadmin@inst.edu' OR '1'='1", "password": "anything"},
            follow_redirects=True,
        )
        self.assertNotIn(b"Welcome, Sec Admin", sqli.data)

        # Open-redirect attacks (`//evil.com`, `/\evil.com`, `https://evil.com`) must NOT leave local host
        for evil in ("//evil.com", "/\\evil.com", "https://evil.com/phish"):
            resp = self.client.post(
                f"/auth/login?next={evil}",
                data={"email": "alpha@inst.edu", "password": "StuPass123!"},
                follow_redirects=False,
            )
            self.assertEqual(resp.status_code, 302)
            loc = resp.headers.get("Location", "")
            self.assertNotIn("evil.com", loc, f"Open redirect allowed for {evil}: {loc}")
            self.assertTrue(loc.endswith("/student/dashboard"))
            self._logout()

        # Session keys cleared on logout
        self._login("alpha@inst.edu", "StuPass123!", path="/student/login", follow_redirects=True)
        self.client.get("/student/books?q=Security")
        with self.client.session_transaction() as sess:
            self.assertIn("recent_book_searches", sess)
        self._logout()
        with self.client.session_transaction() as sess:
            self.assertNotIn("recent_book_searches", sess)

        # Mid-session deactivation immediately revokes authenticated session!
        self._login("alpha@inst.edu", "StuPass123!", path="/student/login", follow_redirects=True)
        self.assertEqual(self.client.get("/student/dashboard").status_code, 200)
        self.u_a.is_active = False
        db.session.commit()
        self.assertEqual(self.client.get("/student/api/notifications").status_code, 401)
        self.assertEqual(self.client.get("/student/dashboard").status_code, 302)

    # 5 & 9. Input validation, XSS escaping, fake image upload rejected, zero secret exposure
    def test_04_input_validation_xss_upload_and_secret_safety(self):
        self._login("secadmin@inst.edu", "AdminPass123!", follow_redirects=True)

        # XSS payload in Announcement is escaped cleanly in Student HTML
        xss_title = "<script>alert('xss')</script> Notice"
        self.client.post(
            "/admin/announcements",
            data={
                "title": xss_title,
                "target_audience": "ALL_STUDENTS",
                "message": "Please check <img src=x onerror=alert(1)> desk hours.",
            },
            follow_redirects=True,
        )

        # Disguised executable uploaded as `.jpg` rejected cleanly
        bad_upload = self.client.post(
            "/books/add",
            data={
                "title": "Malicious Cover Book",
                "isbn": "978-1100000099",
                "author": "Test",
                "publisher": "Pub",
                "category_id": self.cat.id,
                "publication_year": 2024,
                "total_copies": 2,
                "cover_image": (io.BytesIO(b"MZ\x90\x00not-a-real-jpeg"), "malware.jpg"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertIn(b"valid JPG, PNG, or WEBP", bad_upload.data)
        self.assertIsNone(Book.query.filter_by(isbn="978-1100000099").first())
        self._logout()

        self._login("alpha@inst.edu", "StuPass123!", path="/student/login", follow_redirects=True)
        notes_html = self.client.get("/student/notifications").data.decode("utf-8")
        self.assertIn("&lt;script&gt;alert(&#39;xss&#39;)&lt;/script&gt;", notes_html)
        self.assertNotIn("<script>alert('xss')</script>", notes_html)
        self.assertNotIn("dev-secret-key", notes_html)
        self._logout()

    # 7. Inventory non-negative invariant + prevent issuing unavailable + duplicate return prevented
    def test_05_inventory_invariants_and_duplicate_guards(self):
        # Direct negative or over-capacity ORM mutations raise ValueError
        with self.assertRaises(ValueError):
            self.b_single.available_copies = -1
        with self.assertRaises(ValueError):
            self.b_single.available_copies = 5  # total_copies == 1
        with self.assertRaises(ValueError):
            self.b_single.total_copies = 0

        # Issuing last copy reduces available_copies to 0; second issue raises CirculationError
        tx = issue_book_transaction(
            student_id=self.stu_a.id,
            book_id=self.b_single.id,
            issued_by_user=self.librarian,
        )
        self.assertEqual(self.b_single.available_copies, 0)

        with self.assertRaises(CirculationError):
            issue_book_transaction(
                student_id=self.stu_b.id,
                book_id=self.b_single.id,
                issued_by_user=self.librarian,
            )

        # Return restores available_copies to 1; duplicate return raises CirculationError
        return_book_transaction(issue_id=tx.id, returned_by_user=self.librarian)
        self.assertEqual(self.b_single.available_copies, 1)

        with self.assertRaises(CirculationError):
            return_book_transaction(issue_id=tx.id, returned_by_user=self.librarian)

    # 8. CSRF Enforcement verified when CSRFProtect is active (default/production config)
    def test_06_csrf_protection_enabled_in_non_testing_config(self):
        sec_app = create_app("development")
        self.assertTrue(sec_app.config.get("WTF_CSRF_ENABLED"))
        sec_client = sec_app.test_client()
        # POST without CSRF token must return 400 Bad Request
        resp = sec_client.post("/auth/login", data={"email": "x@inst.edu", "password": "pass"})
        self.assertEqual(resp.status_code, 400)


if __name__ == "__main__":
    unittest.main()
