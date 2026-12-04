"""
Phase 3.4 Test Suite — Librarian Management Module
Covers all 13 verification requirements:
 1. Create a librarian account (and block role escalation).
 2. Login using librarian credentials.
 3. Reject duplicate email addresses.
 4. Reject duplicate Staff IDs.
 5. Edit librarian information without changing password + separate password reset.
 6. Search librarians (name, email, Staff ID).
 7. Apply filters (department, active/inactive status, combined + sort).
 8. Activate a librarian.
 9. Deactivate a librarian (records preserved).
10. Confirm deactivated librarians cannot log in.
11. Confirm librarians cannot access administrator routes (403 Forbidden).
12. Confirm administrators can still access all existing modules.
13. Confirm student registration still works + DB persistence after restart.
"""

import unittest

from app import create_app, db
from app.models.librarian import Librarian
from app.models.student import Student
from app.models.user import User


class Phase34LibrarianManagementTestCase(unittest.TestCase):
    """Comprehensive tests for Phase 3.4 Librarian Management."""

    def setUp(self):
        self.app = create_app("testing")
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()

        # Provision Admin
        self.admin = User(
            full_name="Chief Admin",
            email="lib_admin@inst.edu",
            role=User.ROLE_ADMIN,
            is_active=True,
        )
        self.admin.set_password("AdminPass123!")
        db.session.add(self.admin)

        # Provision 1 Active Librarian & 1 Inactive Librarian
        self.lib1 = User(
            full_name="Clara Oswald",
            email="clara@inst.edu",
            role=User.ROLE_LIBRARIAN,
            is_active=True,
        )
        self.lib1.set_password("ClaraPass123!")
        db.session.add(self.lib1)
        db.session.flush()
        db.session.add(
            Librarian(
                user_id=self.lib1.id,
                staff_id="LIB-2026-001",
                department="Reference Desk",
                phone_number="9876500001",
            )
        )

        self.lib2 = User(
            full_name="Arthur Pendelton",
            email="arthur@inst.edu",
            role=User.ROLE_LIBRARIAN,
            is_active=False,
        )
        self.lib2.set_password("ArthurPass123!")
        db.session.add(self.lib2)
        db.session.flush()
        db.session.add(
            Librarian(
                user_id=self.lib2.id,
                staff_id="LIB-2026-002",
                department="Digital Archives",
                phone_number="9876500002",
            )
        )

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

    # 1 & 2. Create librarian account (privilege escalation blocked) & login works
    def test_01_create_librarian_and_login(self):
        self._login("lib_admin@inst.edu", "AdminPass123!")

        resp = self.client.post(
            "/admin/staff/add",
            data={
                "full_name": "Nora Reid",
                "email": "nora@inst.edu",
                "staff_id": "LIB-2026-003",
                "phone_number": "9998887776",
                "department": "Circulation",
                "password": "NoraPassword123!",
                "confirm_password": "NoraPassword123!",
                "role": "ADMIN",  # Attempt privilege escalation; must be ignored
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"created successfully", resp.data)

        created = User.query.filter_by(email="nora@inst.edu").first()
        self.assertIsNotNone(created)
        self.assertEqual(created.role, User.ROLE_LIBRARIAN)
        self.assertNotEqual(created.password_hash, "NoraPassword123!")
        self.assertTrue(created.check_password("NoraPassword123!"))
        self.assertEqual(created.librarian.staff_id, "LIB-2026-003")
        self.assertEqual(created.librarian.department, "Circulation")

        self._logout()

        # Login with new librarian credentials
        lib_login = self._login("nora@inst.edu", "NoraPassword123!")
        self.assertEqual(lib_login.status_code, 200)
        self.assertIn(b"Library Staff", lib_login.data)
        self.assertIn(b"Welcome, Nora Reid", lib_login.data)

    # 3 & 4. Reject duplicate emails and duplicate Staff IDs
    def test_02_reject_duplicate_email_and_staff_id(self):
        self._login("lib_admin@inst.edu", "AdminPass123!")

        dup_email = self.client.post(
            "/admin/staff/add",
            data={
                "full_name": "Dup Email",
                "email": "clara@inst.edu",
                "staff_id": "LIB-2026-099",
                "department": "Circulation",
                "password": "Password123!",
                "confirm_password": "Password123!",
            },
            follow_redirects=True,
        )
        self.assertIn(b"email address already exists", dup_email.data)

        dup_sid = self.client.post(
            "/admin/staff/add",
            data={
                "full_name": "Dup Staff",
                "email": "unique_lib@inst.edu",
                "staff_id": "LIB-2026-001",
                "department": "Circulation",
                "password": "Password123!",
                "confirm_password": "Password123!",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Staff ID is already assigned", dup_sid.data)

    # 5. Edit librarian without altering password + separate password reset
    def test_03_edit_librarian_and_separate_password_reset(self):
        self._login("lib_admin@inst.edu", "AdminPass123!")
        original_hash = self.lib1.password_hash

        resp = self.client.post(
            f"/admin/staff/{self.lib1.id}/edit",
            data={
                "full_name": "Clara M. Oswald",
                "email": "clara.updated@inst.edu",
                "staff_id": "LIB-2026-001",
                "phone_number": "1234500099",
                "department": "Acquisitions",
            },
            follow_redirects=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"updated successfully", resp.data)

        updated = db.session.get(User, self.lib1.id)
        self.assertEqual(updated.full_name, "Clara M. Oswald")
        self.assertEqual(updated.email, "clara.updated@inst.edu")
        self.assertEqual(updated.librarian.department, "Acquisitions")
        self.assertEqual(updated.librarian.phone_number, "1234500099")
        # Password must remain untouched on edit
        self.assertEqual(updated.password_hash, original_hash)
        self.assertTrue(updated.check_password("ClaraPass123!"))

        # Separate password reset operation
        reset_resp = self.client.post(
            f"/admin/staff/{self.lib1.id}/reset-password",
            data={
                "new_password": "NewClaraPass456!",
                "confirm_password": "NewClaraPass456!",
            },
            follow_redirects=True,
        )
        self.assertEqual(reset_resp.status_code, 200)
        self.assertIn(b"reset successfully", reset_resp.data)
        self.assertTrue(db.session.get(User, self.lib1.id).check_password("NewClaraPass456!"))

    def _extract_table_html(self, response) -> str:
        html = response.data.decode("utf-8")
        return html.split('<table class="table admin-table')[1].split("</table>")[0]

    # 6 & 7. Search and combined filters + profile view
    def test_04_search_filters_sorting_and_profile(self):
        self._login("lib_admin@inst.edu", "AdminPass123!")

        # Dashboard summary cards
        dash = self.client.get("/admin/staff")
        self.assertEqual(dash.status_code, 200)
        html = dash.data.decode("utf-8")
        self.assertIn("Total Librarians", html)
        self.assertIn("Active Librarians", html)
        self.assertIn("Inactive Librarians", html)
        self.assertIn("Recently Added", html)

        # Search by name, email, Staff ID (verify inside filtered table)
        t_name = self._extract_table_html(self.client.get("/admin/staff?q=Clara"))
        self.assertIn("Clara Oswald", t_name)
        self.assertNotIn("Arthur Pendelton", t_name)

        t_email = self._extract_table_html(self.client.get("/admin/staff?q=arthur@inst.edu"))
        self.assertIn("Arthur Pendelton", t_email)
        self.assertNotIn("Clara Oswald", t_email)

        t_sid = self._extract_table_html(self.client.get("/admin/staff?q=LIB-2026-002"))
        self.assertIn("Arthur Pendelton", t_sid)
        self.assertNotIn("Clara Oswald", t_sid)

        # Filter by Department
        t_dept = self._extract_table_html(self.client.get("/admin/staff?department=Digital+Archives"))
        self.assertIn("Arthur Pendelton", t_dept)
        self.assertNotIn("Clara Oswald", t_dept)

        # Filter by Status
        t_act = self._extract_table_html(self.client.get("/admin/staff?status=active"))
        self.assertIn("Clara Oswald", t_act)
        self.assertNotIn("Arthur Pendelton", t_act)

        t_inact = self._extract_table_html(self.client.get("/admin/staff?status=inactive"))
        self.assertIn("Arthur Pendelton", t_inact)
        self.assertNotIn("Clara Oswald", t_inact)

        # Combined search + filter returning empty table state
        t_combo = self._extract_table_html(self.client.get("/admin/staff?q=Clara&status=inactive"))
        self.assertIn("No librarians found", t_combo)

        # Sort
        sort_res = self.client.get("/admin/staff?sort=name_asc")
        self.assertEqual(sort_res.status_code, 200)

        # Profile page
        prof = self.client.get(f"/admin/staff/{self.lib1.id}")
        self.assertEqual(prof.status_code, 200)
        self.assertIn(b"Account &amp; Operational Activity", prof.data)
        self.assertIn(b"Live Records", prof.data)
        self.assertIn(b"Reference Desk", prof.data)

    # 8, 9, 10. Activate & Deactivate + Login Blocking + Record Preservation
    def test_05_activate_deactivate_blocks_login_and_preserves_records(self):
        self._login("lib_admin@inst.edu", "AdminPass123!")

        # Deactivate Clara
        deact = self.client.post(f"/admin/staff/{self.lib1.id}/toggle-status", follow_redirects=True)
        self.assertEqual(deact.status_code, 200)
        self.assertIn(b"deactivated", deact.data)
        self.assertIsNotNone(db.session.get(User, self.lib1.id))
        self.assertFalse(db.session.get(User, self.lib1.id).is_active)

        self._logout()

        # Deactivated librarian cannot log in
        blocked = self._login("clara@inst.edu", "ClaraPass123!")
        self.assertIn(b"deactivated", blocked.data)
        self.assertEqual(self.client.get("/librarian/dashboard", follow_redirects=False).status_code, 302)

        # Activate Clara again
        self._login("lib_admin@inst.edu", "AdminPass123!")
        act = self.client.post(f"/admin/staff/{self.lib1.id}/toggle-status", follow_redirects=True)
        self.assertIn(b"activated", act.data)
        self.assertTrue(db.session.get(User, self.lib1.id).is_active)
        self._logout()

        # Reactivated librarian can log in
        ok = self._login("clara@inst.edu", "ClaraPass123!")
        self.assertIn(b"Library Staff", ok.data)

    # 11. Security: Librarians cannot access admin routes or target admin accounts
    def test_06_librarian_cannot_access_admin_routes_or_modify_admin(self):
        admin_routes_get = [
            "/admin/dashboard",
            "/admin/staff",
            "/admin/staff/add",
            f"/admin/staff/{self.lib1.id}",
            f"/admin/staff/{self.lib1.id}/edit",
            f"/admin/staff/{self.lib1.id}/reset-password",
            "/admin/students",
        ]

        # Unauthenticated -> 302 redirect to login
        for r in admin_routes_get:
            resp = self.client.get(r, follow_redirects=False)
            self.assertEqual(resp.status_code, 302)
            self.assertIn("/auth/login", resp.headers["Location"])

        # Librarian -> 403 Forbidden
        self._login("clara@inst.edu", "ClaraPass123!")
        for r in admin_routes_get:
            self.assertEqual(self.client.get(r).status_code, 403)
        self.assertEqual(self.client.post(f"/admin/staff/{self.lib2.id}/toggle-status").status_code, 403)
        self.assertEqual(self.client.post(f"/admin/staff/{self.admin.id}/toggle-status").status_code, 403)
        self._logout()

        # Admin cannot target another ADMIN via /admin/staff/<admin_id>/...
        self._login("lib_admin@inst.edu", "AdminPass123!")
        self.assertEqual(self.client.get(f"/admin/staff/{self.admin.id}/edit").status_code, 404)
        self.assertEqual(self.client.post(f"/admin/staff/{self.admin.id}/toggle-status").status_code, 404)

    # 12 & 13. Admin modules, student registration, and restart persistence
    def test_07_existing_modules_student_registration_and_persistence(self):
        # Student registration still works
        reg = self.client.post(
            "/auth/register",
            data={
                "full_name": "Reg Student",
                "roll_number": "RS-01",
                "email": "reg_stu@inst.edu",
                "department": "CS",
                "academic_year": "2026",
                "password": "StuPassword123!",
                "confirm_password": "StuPassword123!",
            },
            follow_redirects=True,
        )
        self.assertEqual(reg.status_code, 200)
        self.assertIn(b"Registration successful", reg.data)

        # Admin can still access all modules
        self._login("lib_admin@inst.edu", "AdminPass123!")
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 200)
        self.assertEqual(self.client.get("/admin/students").status_code, 200)
        self.assertEqual(self.client.get("/admin/staff").status_code, 200)
        self.assertEqual(self.client.get("/admin/api/dashboard").status_code, 200)
        self._logout()

        # Persistence across fresh app context
        self.ctx.pop()
        new_app = create_app("testing")
        with new_app.app_context():
            self.assertEqual(User.query.filter_by(role=User.ROLE_LIBRARIAN).count(), 2)
            self.assertEqual(Student.query.count(), 1)
        self.ctx = self.app.app_context()
        self.ctx.push()


if __name__ == "__main__":
    unittest.main()
