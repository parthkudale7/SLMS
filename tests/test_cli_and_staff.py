"""
Test suite for CLI Admin & Librarian Creation, Security Constraints, and Staff Management.
"""

import unittest
from app import create_app, db
from app.models.user import User


class CliAndStaffTestCase(unittest.TestCase):
    """Test suite for Admin and Librarian provisioning and access control."""

    @classmethod
    def setUpClass(cls):
        cls.app = create_app("testing")
        cls.app_context = cls.app.app_context()
        cls.app_context.push()
        db.create_all()

    @classmethod
    def tearDownClass(cls):
        db.session.remove()
        db.drop_all()
        cls.app_context.pop()

    def setUp(self):
        self.client = self.app.test_client()
        self.runner = self.app.test_cli_runner()

    def test_01_create_admin_cli_success(self):
        """Test successful admin creation via Flask CLI."""
        result = self.runner.invoke(args=[
            "create-admin",
            "--name", "System Administrator",
            "--email", "primary_admin@institution.edu",
            "--password", "StrongAdminPass123!",
        ])

        self.assertEqual(result.exit_code, 0)
        self.assertIn("created successfully", result.output)

        admin = User.query.filter_by(email="primary_admin@institution.edu").first()
        self.assertIsNotNone(admin)
        self.assertEqual(admin.role, User.ROLE_ADMIN)
        self.assertTrue(admin.check_password("StrongAdminPass123!"))
        self.assertNotEqual(admin.password_hash, "StrongAdminPass123!")

    def test_02_create_admin_cli_validation(self):
        """Test CLI validation prevents duplicate, short password, and invalid email."""
        # 1. Duplicate email
        dup_res = self.runner.invoke(args=[
            "create-admin",
            "--name", "Duplicate Admin",
            "--email", "primary_admin@institution.edu",
            "--password", "StrongAdminPass123!",
        ])
        self.assertIn("already exists", dup_res.output)

        # 2. Invalid email format
        bad_email = self.runner.invoke(args=[
            "create-admin",
            "--name", "Bad Email Admin",
            "--email", "not-an-email",
            "--password", "StrongAdminPass123!",
        ])
        self.assertIn("not a valid email address", bad_email.output)

        # 3. Short password
        short_pwd = self.runner.invoke(args=[
            "create-admin",
            "--name", "Short Pwd Admin",
            "--email", "shortpwd@institution.edu",
            "--password", "123",
        ])
        self.assertIn("at least 8 characters", short_pwd.output)

    def test_03_create_librarian_cli_success(self):
        """Test successful librarian creation via Flask CLI."""
        result = self.runner.invoke(args=[
            "create-librarian",
            "--name", "Eleanor Vance",
            "--email", "eleanor@institution.edu",
            "--password", "LibrarianPass2026!",
        ])

        self.assertEqual(result.exit_code, 0)
        self.assertIn("created successfully", result.output)

        lib = User.query.filter_by(email="eleanor@institution.edu").first()
        self.assertIsNotNone(lib)
        self.assertEqual(lib.role, User.ROLE_LIBRARIAN)
        self.assertTrue(lib.check_password("LibrarianPass2026!"))

    def test_04_create_librarian_cli_validation(self):
        """Test librarian CLI validation prevents duplicates."""
        dup = self.runner.invoke(args=[
            "create-librarian",
            "--name", "Duplicate Staff",
            "--email", "eleanor@institution.edu",
            "--password", "LibrarianPass2026!",
        ])
        self.assertIn("already exists", dup.output)

    def test_05_admin_login_and_dashboard_redirect(self):
        """Test admin login redirects to /admin/dashboard."""
        resp = self.client.post("/auth/login", data={
            "email": "primary_admin@institution.edu",
            "password": "StrongAdminPass123!",
        }, follow_redirects=True)

        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"System Administrator", resp.data)
        self.assertIn(b"Manage Staff", resp.data)
        self.client.get("/auth/logout")

    def test_06_librarian_login_and_dashboard_redirect(self):
        """Test librarian login redirects to /librarian/dashboard."""
        resp = self.client.post("/auth/login", data={
            "email": "eleanor@institution.edu",
            "password": "LibrarianPass2026!",
        }, follow_redirects=True)

        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Library Staff", resp.data)
        self.assertIn(b"Daily Library Operations", resp.data)
        self.client.get("/auth/logout")

    def test_07_manage_staff_access_control(self):
        """Test /admin/staff access control across roles."""
        # Unauthenticated -> redirect to login
        unauth = self.client.get("/admin/staff", follow_redirects=False)
        self.assertEqual(unauth.status_code, 302)
        self.assertTrue("/auth/login" in unauth.headers["Location"])

        # Librarian -> 403 Forbidden
        self.client.post("/auth/login", data={"email": "eleanor@institution.edu", "password": "LibrarianPass2026!"})
        lib_access = self.client.get("/admin/staff")
        self.assertEqual(lib_access.status_code, 403)
        self.client.get("/auth/logout")

        # Admin -> 200 OK (Displays registered librarians)
        self.client.post("/auth/login", data={"email": "primary_admin@institution.edu", "password": "StrongAdminPass123!"})
        admin_access = self.client.get("/admin/staff")
        self.assertEqual(admin_access.status_code, 200)
        self.assertIn(b"Manage Staff", admin_access.data)
        self.assertIn(b"Eleanor Vance", admin_access.data)
        self.client.get("/auth/logout")


if __name__ == "__main__":
    unittest.main()
