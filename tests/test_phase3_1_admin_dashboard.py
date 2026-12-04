"""
Phase 3.1 Test Suite — Admin Dashboard Foundation, Database Statistics,
Sidebar Navigation, Role Authorization, and Regression Checks.
"""

import unittest
from app import create_app, db
from app.models.user import User
from app.models.student import Student


class Phase3AdminDashboardTestCase(unittest.TestCase):
    """Comprehensive tests for Phase 3.1 Admin Dashboard."""

    ADMIN_ROUTES = [
        "/admin/dashboard",
        "/admin/students",
        "/admin/staff",
        "/admin/books",
        "/admin/categories",
        "/admin/issue-return",
        "/admin/reports",
        "/admin/settings",
    ]

    @classmethod
    def setUpClass(cls):
        cls.app = create_app("testing")
        cls.app_context = cls.app.app_context()
        cls.app_context.push()
        db.create_all()

        # Provision Admin
        admin = User(
            full_name="Phase3 Admin",
            email="p3admin@institution.edu",
            role=User.ROLE_ADMIN,
            is_active=True,
        )
        admin.set_password("AdminPass123!")
        db.session.add(admin)

        # Provision Librarian
        librarian = User(
            full_name="Phase3 Librarian",
            email="p3lib@institution.edu",
            role=User.ROLE_LIBRARIAN,
            is_active=True,
        )
        librarian.set_password("LibPass123!")
        db.session.add(librarian)

        # Provision 2 Students
        s1 = User(
            full_name="Student One",
            email="student1@institution.edu",
            role=User.ROLE_STUDENT,
            is_active=True,
        )
        s1.set_password("StudentPass123!")
        db.session.add(s1)
        db.session.flush()
        db.session.add(
            Student(
                user_id=s1.id,
                roll_number="P3-001",
                department="Computer Science",
                academic_year="2026",
            )
        )

        s2 = User(
            full_name="Student Two",
            email="student2@institution.edu",
            role=User.ROLE_STUDENT,
            is_active=True,
        )
        s2.set_password("StudentPass123!")
        db.session.add(s2)
        db.session.flush()
        db.session.add(
            Student(
                user_id=s2.id,
                roll_number="P3-002",
                department="Information Technology",
                academic_year="2026",
            )
        )

        db.session.commit()

    @classmethod
    def tearDownClass(cls):
        db.session.remove()
        db.drop_all()
        cls.app_context.pop()

    def setUp(self):
        self.client = self.app.test_client()

    def _login(self, email, password):
        return self.client.post(
            "/auth/login",
            data={"email": email, "password": password},
            follow_redirects=True,
        )

    def _logout(self):
        return self.client.get("/auth/logout", follow_redirects=True)

    # 1. Admin login opens the admin dashboard
    def test_01_admin_login_opens_dashboard(self):
        resp = self._login("p3admin@institution.edu", "AdminPass123!")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"System Administrator", resp.data)
        self.assertIn(b"Welcome, Phase3 Admin", resp.data)
        self.assertIn(b"Admin Dashboard", resp.data)
        self._logout()

    # 2. Dashboard statistics & analytics load real DB state
    def test_02_dashboard_statistics_and_empty_states(self):
        self._login("p3admin@institution.edu", "AdminPass123!")
        resp = self.client.get("/admin/dashboard")
        self.assertEqual(resp.status_code, 200)
        html = resp.data.decode("utf-8")

        # 4 main stat card headings
        self.assertIn("Total Books", html)
        self.assertIn("Total Students", html)
        self.assertIn("Books Currently Issued", html)
        self.assertIn("Overdue Books", html)

        # Real DB count for students (2) and live zero counts for circulation & books
        self.assertIn("2 active student account(s) in database", html)
        self.assertIn("Total Issued: 0", html)
        self.assertIn("Today&#39;s Returns: 0", html) if "Today&#39;s Returns: 0" in html else self.assertIn("Today's Returns: 0", html)

        # Analytics & borrowing sections
        self.assertIn("Monthly Book Issuing Trends", html)
        self.assertIn("Book Category Distribution", html)
        self.assertIn("Library Usage Overview", html)
        self.assertIn("Recent Borrowing Activity", html)

        # Real recent activity records from DB
        self.assertIn("Recent Activity", html)
        self.assertIn("Student Two", html)
        self.assertIn("P3-002", html)
        self.assertIn("Phase3 Librarian", html)

        # Quick actions
        self.assertIn("Add Student", html)
        self.assertIn("Add Librarian", html)
        self.assertIn("Manage Books", html)
        self.assertIn("View Reports", html)
        self._logout()

    # 3. Admin sidebar navigation works for all links
    def test_03_admin_sidebar_navigation_works(self):
        self._login("p3admin@institution.edu", "AdminPass123!")
        for route in self.ADMIN_ROUTES:
            resp = self.client.get(route)
            self.assertEqual(resp.status_code, 200, f"Route {route} failed for admin")
            self.assertIn(b"admin-sidebar", resp.data)
            self.assertIn(b"admin-topbar", resp.data)
        self._logout()

    # 4. Logout works
    def test_04_admin_logout_works(self):
        self._login("p3admin@institution.edu", "AdminPass123!")
        logout_resp = self._logout()
        self.assertEqual(logout_resp.status_code, 200)
        self.assertIn(b"signed out successfully", logout_resp.data)

        # Verify session is cleared
        check = self.client.get("/admin/dashboard", follow_redirects=False)
        self.assertEqual(check.status_code, 302)
        self.assertIn("/auth/login", check.headers["Location"])

    # 5. Student cannot access any admin route
    def test_05_student_blocked_from_admin_routes(self):
        self._login("student1@institution.edu", "StudentPass123!")
        for route in self.ADMIN_ROUTES:
            resp = self.client.get(route)
            self.assertEqual(resp.status_code, 403, f"Student accessed {route}")
        self._logout()

    # 6. Librarian cannot access any admin route
    def test_06_librarian_blocked_from_admin_routes(self):
        self._login("p3lib@institution.edu", "LibPass123!")
        for route in self.ADMIN_ROUTES:
            resp = self.client.get(route)
            self.assertEqual(resp.status_code, 403, f"Librarian accessed {route}")
        self._logout()

    # 7. Unauthenticated access redirects safely
    def test_07_unauthenticated_redirected(self):
        for route in self.ADMIN_ROUTES:
            resp = self.client.get(route, follow_redirects=False)
            self.assertEqual(resp.status_code, 302)
            self.assertIn("/auth/login", resp.headers["Location"])

    # 8. Existing landing page & auth registration reflect live stats
    def test_08_landing_page_and_registration_reflect_in_dashboard(self):
        landing = self.client.get("/")
        self.assertEqual(landing.status_code, 200)
        self.assertIn(b"Your Library", landing.data)

        # Register a 3rd student and verify count increments to 3 in Admin Dashboard
        reg = self.client.post(
            "/auth/register",
            data={
                "full_name": "Student Three",
                "roll_number": "P3-003",
                "email": "student3@institution.edu",
                "department": "Data Science",
                "academic_year": "2026",
                "password": "StudentPass123!",
                "confirm_password": "StudentPass123!",
            },
            follow_redirects=True,
        )
        self.assertEqual(reg.status_code, 200)
        self.assertIn(b"Registration successful", reg.data)

        self._login("p3admin@institution.edu", "AdminPass123!")
        dash = self.client.get("/admin/dashboard")
        self.assertIn(b"3 active student account(s) in database", dash.data)
        self.assertIn(b"Student Three", dash.data)
        self._logout()

    # 9. Responsive shell & static CSS/JS assets load properly
    def test_09_responsive_elements_and_static_assets(self):
        self._login("p3admin@institution.edu", "AdminPass123!")
        dash = self.client.get("/admin/dashboard")
        self.assertIn(b'name="viewport"', dash.data)
        self.assertIn(b'id="sidebarToggleBtn"', dash.data)
        self.assertIn(b'id="sidebarCloseBtn"', dash.data)
        self.assertIn(b'id="adminSidebarBackdrop"', dash.data)
        self.assertIn(b'id="adminScrollArea"', dash.data)
        self.assertIn(b"table-responsive", dash.data)
        self._logout()

        with self.client.get("/static/css/admin.css") as css_resp:
            self.assertEqual(css_resp.status_code, 200)
            self.assertIn(b".admin-sidebar-nav ul", css_resp.data)
            self.assertIn(b"padding-left: 0;", css_resp.data)
            self.assertIn(b"overflow-x: hidden;", css_resp.data)
            self.assertIn(b".admin-scroll-area", css_resp.data)
            self.assertIn(b"@media (max-width: 991.98px)", css_resp.data)
            self.assertIn(b"@media (max-width: 767.98px)", css_resp.data)

        with self.client.get("/static/js/admin.js") as js_resp:
            self.assertEqual(js_resp.status_code, 200)
            self.assertIn(b"initAdminSidebar", js_resp.data)


if __name__ == "__main__":
    unittest.main()
