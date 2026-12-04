"""
Phase 3.3 Test Suite — Student Management Module
Covers: CRUD (Add, Edit, View Profile), Search & Combined Filters, Pagination,
Activation/Deactivation & Login Block, RBAC Security, and Persistence.
"""

import unittest

from app import create_app, db
from app.models.student import Student
from app.models.user import User


class Phase33StudentManagementTestCase(unittest.TestCase):
    """Comprehensive tests for Phase 3.3 Student Management."""

    def setUp(self):
        self.app = create_app("testing")
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()

        # Provision Admin & Librarian
        admin = User(
            full_name="Student Admin",
            email="sm_admin@inst.edu",
            role=User.ROLE_ADMIN,
            is_active=True,
        )
        admin.set_password("AdminPass123!")
        db.session.add(admin)

        librarian = User(
            full_name="Student Librarian",
            email="sm_lib@inst.edu",
            role=User.ROLE_LIBRARIAN,
            is_active=True,
        )
        librarian.set_password("LibPass123!")
        db.session.add(librarian)

        # Seed 2 initial students
        s1_user = User(
            full_name="Aarav Patel",
            email="aarav@inst.edu",
            role=User.ROLE_STUDENT,
            is_active=True,
        )
        s1_user.set_password("StuPass123!")
        db.session.add(s1_user)
        db.session.flush()
        self.s1 = Student(
            user_id=s1_user.id,
            student_id="STU-2026-001",
            roll_number="CS26-001",
            department="Computer Science",
            academic_year="2026",
            phone_number="9876543210",
        )
        db.session.add(self.s1)

        s2_user = User(
            full_name="Maya Nair",
            email="maya@inst.edu",
            role=User.ROLE_STUDENT,
            is_active=False,
        )
        s2_user.set_password("StuPass123!")
        db.session.add(s2_user)
        db.session.flush()
        self.s2 = Student(
            user_id=s2_user.id,
            student_id="STU-2026-002",
            roll_number="EC26-002",
            department="Electronics",
            academic_year="2025",
            phone_number=None,
        )
        db.session.add(self.s2)

        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _login(self, email, password):
        return self.client.post(
            "/auth/login",
            data={"email": email, "password": password},
            follow_redirects=True,
        )

    def _logout(self):
        return self.client.get("/auth/logout", follow_redirects=True)

    # 1. Student Management Dashboard & Summary Cards
    def test_01_student_management_page_and_summary_cards(self):
        self._login("sm_admin@inst.edu", "AdminPass123!")
        resp = self.client.get("/admin/students")
        self.assertEqual(resp.status_code, 200)
        html = resp.data.decode("utf-8")

        self.assertIn("Manage Students", html)
        self.assertIn("Manage student accounts and library access.", html)
        self.assertIn("Total Students", html)
        self.assertIn("Active Students", html)
        self.assertIn("Inactive Students", html)
        self.assertIn("STU-2026-001", html)
        self.assertIn("Aarav Patel", html)
        self.assertIn("Maya Nair", html)

    # 2. Add New Student & Duplicate Prevention
    def test_02_add_student_and_prevent_duplicates(self):
        self._login("sm_admin@inst.edu", "AdminPass123!")

        # Valid add
        resp = self.client.post(
            "/admin/students/add",
            data={
                "full_name": "Rohan Verma",
                "email": "rohan@inst.edu",
                "student_id": "STU-2026-003",
                "roll_number": "IT26-003",
                "department": "Information Technology",
                "academic_year": "2026",
                "phone_number": "9988776655",
                "password": "RohanPass123!",
                "confirm_password": "RohanPass123!",
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"created successfully", resp.data)

        created_user = User.query.filter_by(email="rohan@inst.edu").first()
        self.assertIsNotNone(created_user)
        self.assertEqual(created_user.role, User.ROLE_STUDENT)
        self.assertNotEqual(created_user.password_hash, "RohanPass123!")
        self.assertTrue(created_user.check_password("RohanPass123!"))
        self.assertEqual(created_user.student.student_id, "STU-2026-003")
        self.assertEqual(created_user.student.roll_number, "IT26-003")

        # Duplicate Email
        dup_email = self.client.post(
            "/admin/students/add",
            data={
                "full_name": "Dup Email",
                "email": "rohan@inst.edu",
                "student_id": "STU-2026-099",
                "roll_number": "IT26-099",
                "department": "IT",
                "academic_year": "2026",
                "password": "Password123!",
                "confirm_password": "Password123!",
            },
            follow_redirects=True,
        )
        self.assertIn(b"email address already exists", dup_email.data)

        # Duplicate Student ID
        dup_sid = self.client.post(
            "/admin/students/add",
            data={
                "full_name": "Dup SID",
                "email": "unique1@inst.edu",
                "student_id": "STU-2026-003",
                "roll_number": "IT26-098",
                "department": "IT",
                "academic_year": "2026",
                "password": "Password123!",
                "confirm_password": "Password123!",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Student ID is already assigned", dup_sid.data)

        # Duplicate Roll Number
        dup_roll = self.client.post(
            "/admin/students/add",
            data={
                "full_name": "Dup Roll",
                "email": "unique2@inst.edu",
                "student_id": "STU-2026-097",
                "roll_number": "IT26-003",
                "department": "IT",
                "academic_year": "2026",
                "password": "Password123!",
                "confirm_password": "Password123!",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Roll Number is already registered", dup_roll.data)

    # 3. Edit Student
    def test_03_edit_student_updates_database(self):
        self._login("sm_admin@inst.edu", "AdminPass123!")

        resp = self.client.post(
            f"/admin/students/{self.s1.id}/edit",
            data={
                "full_name": "Aarav K. Patel",
                "email": "aarav.updated@inst.edu",
                "student_id": "STU-2026-001",
                "roll_number": "CS26-001A",
                "department": "Data Science",
                "academic_year": "2027",
                "phone_number": "1112223334",
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"updated successfully", resp.data)

        refreshed = Student.query.get(self.s1.id)
        self.assertEqual(refreshed.user.full_name, "Aarav K. Patel")
        self.assertEqual(refreshed.user.email, "aarav.updated@inst.edu")
        self.assertEqual(refreshed.roll_number, "CS26-001A")
        self.assertEqual(refreshed.department, "Data Science")
        self.assertEqual(refreshed.academic_year, "2027")
        self.assertEqual(refreshed.phone_number, "1112223334")

        # Prevent editing email to collide with Maya's email
        collide = self.client.post(
            f"/admin/students/{self.s1.id}/edit",
            data={
                "full_name": "Aarav K. Patel",
                "email": "maya@inst.edu",
                "student_id": "STU-2026-001",
                "roll_number": "CS26-001A",
                "department": "Data Science",
                "academic_year": "2027",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Another account already uses this email address", collide.data)

    # 4. View Student Profile & Honest Borrowing State
    def test_04_view_student_profile(self):
        self._login("sm_admin@inst.edu", "AdminPass123!")
        resp = self.client.get(f"/admin/students/{self.s1.id}")
        self.assertEqual(resp.status_code, 200)
        html = resp.data.decode("utf-8")

        self.assertIn("Aarav Patel", html)
        self.assertIn("STU-2026-001", html)
        self.assertIn("CS26-001", html)
        self.assertIn("Total Books Borrowed", html)
        self.assertIn("Currently Borrowed Books", html)
        self.assertIn("Overdue Books", html)
        self.assertIn("No Borrowing History", html)
        self.assertIn("Outstanding Fines", html)

    # 5. Search & Combined Filters
    def test_05_search_and_filters_work_together(self):
        self._login("sm_admin@inst.edu", "AdminPass123!")

        # Search by name
        r_name = self.client.get("/admin/students?q=Aarav")
        self.assertIn(b"Aarav Patel", r_name.data)
        self.assertNotIn(b"Maya Nair", r_name.data)

        # Search by email
        r_email = self.client.get("/admin/students?q=maya@inst.edu")
        self.assertIn(b"Maya Nair", r_email.data)
        self.assertNotIn(b"Aarav Patel", r_email.data)

        # Search by Student ID
        r_sid = self.client.get("/admin/students?q=STU-2026-002")
        self.assertIn(b"Maya Nair", r_sid.data)
        self.assertNotIn(b"Aarav Patel", r_sid.data)

        # Search by Roll Number
        r_roll = self.client.get("/admin/students?q=CS26-001")
        self.assertIn(b"Aarav Patel", r_roll.data)
        self.assertNotIn(b"Maya Nair", r_roll.data)

        # Filter by Department
        r_dept = self.client.get("/admin/students?department=Electronics")
        self.assertIn(b"Maya Nair", r_dept.data)
        self.assertNotIn(b"Aarav Patel", r_dept.data)

        # Filter by Academic Year
        r_yr = self.client.get("/admin/students?academic_year=2025")
        self.assertIn(b"Maya Nair", r_yr.data)
        self.assertNotIn(b"Aarav Patel", r_yr.data)

        # Filter by Status: active vs inactive
        r_active = self.client.get("/admin/students?status=active")
        self.assertIn(b"Aarav Patel", r_active.data)
        self.assertNotIn(b"Maya Nair", r_active.data)

        r_inactive = self.client.get("/admin/students?status=inactive")
        self.assertIn(b"Maya Nair", r_inactive.data)
        self.assertNotIn(b"Aarav Patel", r_inactive.data)

        # Combined search + filter returning empty
        r_combo = self.client.get("/admin/students?q=Aarav&status=inactive")
        self.assertIn(b"No students found", r_combo.data)

    # 6. Account Activation & Deactivation + Login Enforcement + Record Preservation
    def test_06_toggle_status_blocks_login_and_preserves_records(self):
        self._login("sm_admin@inst.edu", "AdminPass123!")

        # Deactivate Aarav
        deact = self.client.post(
            f"/admin/students/{self.s1.id}/toggle-status",
            follow_redirects=True,
        )
        self.assertEqual(deact.status_code, 200)
        self.assertIn(b"deactivated", deact.data)

        # Record is NOT deleted
        stu = Student.query.get(self.s1.id)
        self.assertIsNotNone(stu)
        self.assertFalse(stu.user.is_active)

        self._logout()

        # Deactivated student cannot log in
        blocked_login = self._login("aarav@inst.edu", "StuPass123!")
        self.assertIn(b"deactivated", blocked_login.data)
        dash_attempt = self.client.get("/student/dashboard", follow_redirects=False)
        self.assertEqual(dash_attempt.status_code, 302)

        # Admin reactivates Aarav
        self._login("sm_admin@inst.edu", "AdminPass123!")
        act = self.client.post(
            f"/admin/students/{self.s1.id}/toggle-status",
            follow_redirects=True,
        )
        self.assertIn(b"activated", act.data)
        self.assertTrue(Student.query.get(self.s1.id).user.is_active)
        self._logout()

        # Reactivated student can now log in
        ok_login = self._login("aarav@inst.edu", "StuPass123!")
        self.assertIn(b"Student Member", ok_login.data)
        self.assertIn(b"Aarav Patel", ok_login.data)

    # 7. Pagination
    def test_07_pagination_works_for_large_lists(self):
        for i in range(10, 22):
            u = User(full_name=f"Paged Student {i}", email=f"paged{i}@inst.edu", role=User.ROLE_STUDENT, is_active=True)
            u.set_password("StuPass123!")
            db.session.add(u)
            db.session.flush()
            db.session.add(Student(user_id=u.id, student_id=f"STU-P-{i}", roll_number=f"PG-{i}", department="Math", academic_year="2026"))
        db.session.commit()

        self._login("sm_admin@inst.edu", "AdminPass123!")
        p1 = self.client.get("/admin/students?page=1")
        p2 = self.client.get("/admin/students?page=2")
        self.assertEqual(p1.status_code, 200)
        self.assertEqual(p2.status_code, 200)
        self.assertIn(b"Page 1 of 2", p1.data)
        self.assertIn(b"Page 2 of 2", p2.data)

    # 8. Admin-Only Authorization Enforced Across All Student Routes
    def test_08_admin_only_authorization(self):
        routes_get = [
            "/admin/students",
            "/admin/students/add",
            f"/admin/students/{self.s1.id}",
            f"/admin/students/{self.s1.id}/edit",
        ]

        # Unauthenticated -> 302 redirect to login
        for r in routes_get:
            res = self.client.get(r, follow_redirects=False)
            self.assertEqual(res.status_code, 302)
            self.assertIn("/auth/login", res.headers["Location"])
        res_post = self.client.post(f"/admin/students/{self.s1.id}/toggle-status", follow_redirects=False)
        self.assertEqual(res_post.status_code, 302)

        # Student -> 403 Forbidden
        self._login("aarav@inst.edu", "StuPass123!")
        for r in routes_get:
            self.assertEqual(self.client.get(r).status_code, 403)
        self.assertEqual(self.client.post(f"/admin/students/{self.s1.id}/toggle-status").status_code, 403)
        self._logout()

        # Librarian -> 403 Forbidden
        self._login("sm_lib@inst.edu", "LibPass123!")
        for r in routes_get:
            self.assertEqual(self.client.get(r).status_code, 403)
        self.assertEqual(self.client.post(f"/admin/students/{self.s1.id}/toggle-status").status_code, 403)
        self._logout()

    # 9. Persistence & Existing Dashboard/Auth Compatibility
    def test_09_persistence_and_existing_dashboard_compatibility(self):
        self._login("sm_admin@inst.edu", "AdminPass123!")
        dash = self.client.get("/admin/dashboard")
        self.assertEqual(dash.status_code, 200)
        self.assertIn(b"Add New Student", dash.data)

        # Verify DB persistence after fresh app context
        self._logout()
        self.ctx.pop()
        new_app = create_app("testing")
        with new_app.app_context():
            self.assertEqual(Student.query.count(), 2)
        self.ctx = self.app.app_context()
        self.ctx.push()


if __name__ == "__main__":
    unittest.main()

