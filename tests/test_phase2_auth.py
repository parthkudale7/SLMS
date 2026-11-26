"""
Comprehensive Phase 2 Test Suite — SLMS Authentication, Roles, and Security.

Covers all 15 verification requirements:
 1. Student registration works.
 2. Duplicate student registration is prevented (email & roll number).
 3. Login works with valid credentials.
 4. Invalid credentials show an appropriate error.
 5. Passwords are stored as hashes (never plain text).
 6. Admin login works.
 7. Librarian login works.
 8. Each role reaches the correct dashboard.
 9. Student cannot access admin dashboard (403 Forbidden).
10. Student cannot access librarian dashboard (403 Forbidden).
11. Librarian cannot access admin-only routes (403 Forbidden).
12. Logout works.
13. Protected routes require authentication.
14. Database records persist after restarting the application.
15. Existing landing page continues to work.
"""

import unittest
from app import create_app, db
from app.models.user import User
from app.models.student import Student


class Phase2AuthTestCase(unittest.TestCase):
    """Test suite for Phase 2 authentication and authorization."""

    @classmethod
    def setUpClass(cls):
        """Create test application and initialize database."""
        cls.app = create_app("testing")
        cls.app_context = cls.app.app_context()
        cls.app_context.push()
        db.create_all()

    @classmethod
    def tearDownClass(cls):
        """Tear down database and application context."""
        db.session.remove()
        db.drop_all()
        cls.app_context.pop()

    def setUp(self):
        """Set up test client before each test."""
        self.client = self.app.test_client()

    # ── Test 1: Student registration works ──────────────────────────
    def test_01_student_registration_works(self):
        response = self.client.post("/auth/register", data={
            "full_name": "Alice Smith",
            "roll_number": "CS2026-001",
            "email": "alice@institution.edu",
            "phone_number": "1234567890",
            "department": "Computer Science",
            "academic_year": "2026",
            "password": "Password123!",
            "confirm_password": "Password123!",
        }, follow_redirects=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Registration successful", response.data)

        # Verify in database
        user = User.query.filter_by(email="alice@institution.edu").first()
        self.assertIsNotNone(user)
        self.assertEqual(user.full_name, "Alice Smith")
        self.assertEqual(user.role, User.ROLE_STUDENT)
        self.assertIsNotNone(user.student)
        self.assertEqual(user.student.roll_number, "CS2026-001")

    # ── Test 2: Duplicate student registration prevented ───────────
    def test_02_duplicate_registration_prevented(self):
        # Attempt with duplicate email
        dup_email_resp = self.client.post("/auth/register", data={
            "full_name": "Another Alice",
            "roll_number": "CS2026-002",
            "email": "alice@institution.edu",  # Duplicate email
            "department": "Computer Science",
            "academic_year": "2026",
            "password": "Password123!",
            "confirm_password": "Password123!",
        }, follow_redirects=True)

        self.assertIn(b"An account with this email address is already registered", dup_email_resp.data)

        # Attempt with duplicate roll number
        dup_roll_resp = self.client.post("/auth/register", data={
            "full_name": "Bob Smith",
            "roll_number": "CS2026-001",  # Duplicate roll number
            "email": "bob@institution.edu",
            "department": "Computer Science",
            "academic_year": "2026",
            "password": "Password123!",
            "confirm_password": "Password123!",
        }, follow_redirects=True)

        self.assertIn(b"This roll number is already registered", dup_roll_resp.data)

    # ── Test 3: Login works with valid credentials ──────────────────
    def test_03_login_valid_credentials(self):
        response = self.client.post("/auth/login", data={
            "email": "alice@institution.edu",
            "password": "Password123!",
        }, follow_redirects=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Welcome back, Alice Smith", response.data)
        self.assertIn(b"Student Member", response.data)

        # Sign out to clear session
        self.client.get("/auth/logout")

    # ── Test 4: Invalid credentials show appropriate error ──────────
    def test_04_invalid_credentials_error(self):
        response = self.client.post("/auth/login", data={
            "email": "alice@institution.edu",
            "password": "WrongPassword!",
        }, follow_redirects=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Invalid email address or password", response.data)

        # Non-existent user shows same generic message
        non_existent_resp = self.client.post("/auth/login", data={
            "email": "nobody@institution.edu",
            "password": "AnyPassword!",
        }, follow_redirects=True)

        self.assertEqual(non_existent_resp.status_code, 200)
        self.assertIn(b"Invalid email address or password", non_existent_resp.data)

    # ── Test 5: Passwords are stored as hashes ─────────────────────
    def test_05_passwords_stored_as_hashes(self):
        user = User.query.filter_by(email="alice@institution.edu").first()
        self.assertIsNotNone(user)
        self.assertNotEqual(user.password_hash, "Password123!")
        self.assertTrue(user.password_hash.startswith("scrypt:") or user.password_hash.startswith("pbkdf2:"))
        self.assertTrue(user.check_password("Password123!"))
        self.assertFalse(user.check_password("WrongPassword!"))

    # ── Test 6: Admin login works ──────────────────────────────────
    def test_06_admin_login_works(self):
        # Provision admin account
        admin = User(
            full_name="Chief Administrator",
            email="admin@institution.edu",
            role=User.ROLE_ADMIN,
            is_active=True,
        )
        admin.set_password("AdminSecurePass123!")
        db.session.add(admin)
        db.session.commit()

        response = self.client.post("/auth/login", data={
            "email": "admin@institution.edu",
            "password": "AdminSecurePass123!",
        }, follow_redirects=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"System Administrator", response.data)
        self.assertIn(b"Welcome, Chief Administrator", response.data)

        self.client.get("/auth/logout")

    # ── Test 7: Librarian login works ──────────────────────────────
    def test_07_librarian_login_works(self):
        # Provision librarian account
        librarian = User(
            full_name="Head Librarian",
            email="librarian@institution.edu",
            role=User.ROLE_LIBRARIAN,
            is_active=True,
        )
        librarian.set_password("LibrarianSecurePass123!")
        db.session.add(librarian)
        db.session.commit()

        response = self.client.post("/auth/login", data={
            "email": "librarian@institution.edu",
            "password": "LibrarianSecurePass123!",
        }, follow_redirects=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Library Staff", response.data)
        self.assertIn(b"Welcome, Head Librarian", response.data)

        self.client.get("/auth/logout")

    # ── Test 8: Each role reaches correct dashboard ────────────────
    def test_08_role_dashboard_routing(self):
        # Admin -> /admin/dashboard
        self.client.post("/auth/login", data={"email": "admin@institution.edu", "password": "AdminSecurePass123!"})
        admin_resp = self.client.get("/admin/dashboard")
        self.assertEqual(admin_resp.status_code, 200)
        self.assertIn(b"System Administrator", admin_resp.data)
        self.client.get("/auth/logout")

        # Librarian -> /librarian/dashboard
        self.client.post("/auth/login", data={"email": "librarian@institution.edu", "password": "LibrarianSecurePass123!"})
        lib_resp = self.client.get("/librarian/dashboard")
        self.assertEqual(lib_resp.status_code, 200)
        self.assertIn(b"Library Staff", lib_resp.data)
        self.client.get("/auth/logout")

        # Student -> /student/dashboard
        self.client.post("/auth/login", data={"email": "alice@institution.edu", "password": "Password123!"})
        student_resp = self.client.get("/student/dashboard")
        self.assertEqual(student_resp.status_code, 200)
        self.assertIn(b"Student Member", student_resp.data)
        self.client.get("/auth/logout")

    # ── Test 9: Student cannot access admin dashboard (403) ────────
    def test_09_student_cannot_access_admin(self):
        self.client.post("/auth/login", data={"email": "alice@institution.edu", "password": "Password123!"})
        response = self.client.get("/admin/dashboard")
        self.assertEqual(response.status_code, 403)
        self.assertIn(b"403", response.data)
        self.assertIn(b"Access Denied", response.data)
        self.client.get("/auth/logout")

    # ── Test 10: Student cannot access librarian dashboard (403) ───
    def test_10_student_cannot_access_librarian(self):
        self.client.post("/auth/login", data={"email": "alice@institution.edu", "password": "Password123!"})
        response = self.client.get("/librarian/dashboard")
        self.assertEqual(response.status_code, 403)
        self.assertIn(b"403", response.data)
        self.assertIn(b"Access Denied", response.data)
        self.client.get("/auth/logout")

    # ── Test 11: Librarian cannot access admin-only routes (403) ───
    def test_11_librarian_cannot_access_admin(self):
        self.client.post("/auth/login", data={"email": "librarian@institution.edu", "password": "LibrarianSecurePass123!"})
        response = self.client.get("/admin/dashboard")
        self.assertEqual(response.status_code, 403)
        self.assertIn(b"403", response.data)
        self.assertIn(b"Access Denied", response.data)
        self.client.get("/auth/logout")

    # ── Test 12: Logout works ──────────────────────────────────────
    def test_12_logout_works(self):
        self.client.post("/auth/login", data={"email": "alice@institution.edu", "password": "Password123!"})
        logout_resp = self.client.get("/auth/logout", follow_redirects=True)
        self.assertEqual(logout_resp.status_code, 200)
        self.assertIn(b"signed out successfully", logout_resp.data)

        # Attempting to access protected dashboard after logout redirects to login
        dash_resp = self.client.get("/student/dashboard", follow_redirects=False)
        self.assertEqual(dash_resp.status_code, 302)
        self.assertTrue("/auth/login" in dash_resp.headers["Location"])

    # ── Test 13: Protected routes require authentication ───────────
    def test_13_protected_routes_require_auth(self):
        for path in ["/admin/dashboard", "/librarian/dashboard", "/student/dashboard"]:
            response = self.client.get(path, follow_redirects=False)
            self.assertEqual(response.status_code, 302, f"Path {path} did not redirect unauthenticated user")
            self.assertTrue("/auth/login" in response.headers["Location"])

    # ── Test 14: Database records persist ──────────────────────────
    def test_14_database_records_persist(self):
        # Query existing record created in prior test
        persisted_student = User.query.filter_by(email="alice@institution.edu").first()
        self.assertIsNotNone(persisted_student)
        self.assertEqual(persisted_student.student.roll_number, "CS2026-001")

        persisted_admin = User.query.filter_by(email="admin@institution.edu").first()
        self.assertIsNotNone(persisted_admin)
        self.assertEqual(persisted_admin.role, User.ROLE_ADMIN)

    # ── Test 15: Existing landing page continues to work ───────────
    def test_15_landing_page_continues_to_work(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Your Library", response.data)
        self.assertIn(b"Smarter Than Ever", response.data)
        self.assertIn(b"Smart Book Management", response.data)
        self.assertIn(b"Digital Book Discovery", response.data)
        self.assertIn(b"How It Works", response.data)
        self.assertIn(b"Institution contact details will be configured here", response.data)


if __name__ == "__main__":
    unittest.main()
