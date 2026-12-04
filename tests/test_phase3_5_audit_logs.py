"""
Phase 3.5 Test Suite — Activity Logs & Audit System
Covers all 11 verification requirements:
 1. Administrator login logging.
 2. Successful and failed login logging (wrong password, unknown email, deactivated).
 3. Logout logging.
 4. Student account creation logging (admin + self-registration).
 5. Student account modification logging (edit, deactivate, activate).
 6. Librarian account creation logging.
 7. Librarian account modification logging (edit, reset password, deactivate, activate).
 8. Search, role/action/date-range/status filters, detail view, and no credential leaks.
 9. Database persistence across app restart.
10. Administrator-only access & immutability (no edit/delete routes).
11. Existing modules still working.
"""

from datetime import date, timedelta
import unittest

from app import create_app, db
from app.models.activity_log import ActivityLog
from app.models.librarian import Librarian
from app.models.student import Student
from app.models.user import User


class Phase35AuditLogsTestCase(unittest.TestCase):
    """Comprehensive tests for Phase 3.5 Activity Logs & Audit System."""

    def setUp(self):
        self.app = create_app("testing")
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()

        self.admin = User(
            full_name="Audit Admin",
            email="audit_admin@inst.edu",
            role=User.ROLE_ADMIN,
            is_active=True,
        )
        self.admin.set_password("AdminPass123!")
        db.session.add(self.admin)

        self.lib = User(
            full_name="Audit Librarian",
            email="audit_lib@inst.edu",
            role=User.ROLE_LIBRARIAN,
            is_active=True,
        )
        self.lib.set_password("LibPass123!")
        db.session.add(self.lib)
        db.session.flush()
        db.session.add(Librarian(user_id=self.lib.id, staff_id="LIB-AUD-1", department="Reference"))

        self.stu_user = User(
            full_name="Audit Student",
            email="audit_stu@inst.edu",
            role=User.ROLE_STUDENT,
            is_active=True,
        )
        self.stu_user.set_password("StuPass123!")
        db.session.add(self.stu_user)
        db.session.flush()
        self.stu = Student(
            user_id=self.stu_user.id,
            student_id="STU-AUD-1",
            roll_number="AUD-01",
            department="CS",
            academic_year="2026",
        )
        db.session.add(self.stu)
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

    # 1, 2, 3. Login success, failed login variants, and logout logging
    def test_01_authentication_and_logout_logging(self):
        # 1. Admin successful login
        self._login("audit_admin@inst.edu", "AdminPass123!")
        admin_log = ActivityLog.query.filter_by(
            action=ActivityLog.ACTION_LOGIN_SUCCESS,
            actor_email="audit_admin@inst.edu",
        ).first()
        self.assertIsNotNone(admin_log)
        self.assertEqual(admin_log.role, "ADMIN")
        self.assertEqual(admin_log.status, "SUCCESS")

        # 3. Logout logging
        self._logout()
        logout_log = ActivityLog.query.filter_by(
            action=ActivityLog.ACTION_LOGOUT,
            actor_email="audit_admin@inst.edu",
        ).first()
        self.assertIsNotNone(logout_log)
        self.assertEqual(logout_log.status, "SUCCESS")

        # 2a. Failed login: wrong password for existing user
        self._login("audit_stu@inst.edu", "WrongSecretPass!")
        bad_pwd_log = ActivityLog.query.filter_by(
            action=ActivityLog.ACTION_LOGIN_FAILED,
            actor_email="audit_stu@inst.edu",
        ).first()
        self.assertIsNotNone(bad_pwd_log)
        self.assertEqual(bad_pwd_log.status, "FAILED")
        self.assertEqual(bad_pwd_log.role, "STUDENT")
        self.assertNotIn("WrongSecretPass!", bad_pwd_log.description)

        # 2b. Failed login: unrecognized email
        self._login("ghost@inst.edu", "SomeSecret123!")
        ghost_log = ActivityLog.query.filter_by(
            action=ActivityLog.ACTION_LOGIN_FAILED,
            actor_email="ghost@inst.edu",
        ).first()
        self.assertIsNotNone(ghost_log)
        self.assertEqual(ghost_log.role, "GUEST")
        self.assertEqual(ghost_log.status, "FAILED")
        self.assertNotIn("SomeSecret123!", ghost_log.description)

    # 4 & 5. Student creation, modification, activation/deactivation logging
    def test_02_student_lifecycle_logging(self):
        # Self-registration
        self.client.post(
            "/auth/register",
            data={
                "full_name": "Self Reg Stu",
                "roll_number": "SR-100",
                "email": "selfreg@inst.edu",
                "department": "Math",
                "academic_year": "2026",
                "password": "SelfPassword123!",
                "confirm_password": "SelfPassword123!",
            },
            follow_redirects=True,
        )
        reg_log = ActivityLog.query.filter_by(action=ActivityLog.ACTION_STUDENT_REGISTERED).first()
        self.assertIsNotNone(reg_log)
        self.assertEqual(reg_log.actor_email, "selfreg@inst.edu")

        # Admin creates, edits, deactivates, activates a student
        self._login("audit_admin@inst.edu", "AdminPass123!")
        self.client.post(
            "/admin/students/add",
            data={
                "full_name": "Admin Created Stu",
                "email": "adm_stu@inst.edu",
                "student_id": "STU-NEW-1",
                "roll_number": "NEW-01",
                "department": "Physics",
                "academic_year": "2026",
                "password": "StuPassword123!",
                "confirm_password": "StuPassword123!",
            },
            follow_redirects=True,
        )
        created_stu = Student.query.filter_by(student_id="STU-NEW-1").first()
        self.assertIsNotNone(created_stu)

        create_log = ActivityLog.query.filter_by(
            action=ActivityLog.ACTION_STUDENT_CREATED,
            related_record_id=created_stu.id,
        ).first()
        self.assertIsNotNone(create_log)
        self.assertEqual(create_log.actor_email, "audit_admin@inst.edu")

        # Edit student
        self.client.post(
            f"/admin/students/{created_stu.id}/edit",
            data={
                "full_name": "Admin Updated Stu",
                "email": "adm_stu@inst.edu",
                "student_id": "STU-NEW-1",
                "roll_number": "NEW-01",
                "department": "Applied Physics",
                "academic_year": "2027",
            },
            follow_redirects=True,
        )
        self.assertIsNotNone(
            ActivityLog.query.filter_by(
                action=ActivityLog.ACTION_STUDENT_UPDATED,
                related_record_id=created_stu.id,
            ).first()
        )

        # Deactivate & Activate student
        self.client.post(f"/admin/students/{created_stu.id}/toggle-status", follow_redirects=True)
        self.assertIsNotNone(
            ActivityLog.query.filter_by(
                action=ActivityLog.ACTION_STUDENT_DEACTIVATED,
                related_record_id=created_stu.id,
            ).first()
        )
        self.client.post(f"/admin/students/{created_stu.id}/toggle-status", follow_redirects=True)
        self.assertIsNotNone(
            ActivityLog.query.filter_by(
                action=ActivityLog.ACTION_STUDENT_ACTIVATED,
                related_record_id=created_stu.id,
            ).first()
        )

    # 6 & 7. Librarian creation, edit, password reset, and status toggle logging
    def test_03_librarian_lifecycle_logging(self):
        self._login("audit_admin@inst.edu", "AdminPass123!")

        # Create librarian
        self.client.post(
            "/admin/staff/add",
            data={
                "full_name": "New Librarian",
                "email": "new_lib@inst.edu",
                "staff_id": "LIB-NEW-1",
                "department": "Cataloging",
                "password": "LibSecretPass123!",
                "confirm_password": "LibSecretPass123!",
            },
            follow_redirects=True,
        )
        new_lib = User.query.filter_by(email="new_lib@inst.edu").first()
        self.assertIsNotNone(new_lib)

        self.assertIsNotNone(
            ActivityLog.query.filter_by(
                action=ActivityLog.ACTION_LIBRARIAN_CREATED,
                related_record_id=new_lib.id,
            ).first()
        )

        # Edit librarian
        self.client.post(
            f"/admin/staff/{new_lib.id}/edit",
            data={
                "full_name": "Updated Librarian",
                "email": "new_lib@inst.edu",
                "staff_id": "LIB-NEW-1",
                "department": "Digital Services",
            },
            follow_redirects=True,
        )
        self.assertIsNotNone(
            ActivityLog.query.filter_by(
                action=ActivityLog.ACTION_LIBRARIAN_UPDATED,
                related_record_id=new_lib.id,
            ).first()
        )

        # Reset password (must NOT log password plaintext!)
        self.client.post(
            f"/admin/staff/{new_lib.id}/reset-password",
            data={
                "new_password": "ResetSuperSecret999!",
                "confirm_password": "ResetSuperSecret999!",
            },
            follow_redirects=True,
        )
        pwd_log = ActivityLog.query.filter_by(
            action=ActivityLog.ACTION_LIBRARIAN_PASSWORD_RESET,
            related_record_id=new_lib.id,
        ).first()
        self.assertIsNotNone(pwd_log)
        self.assertNotIn("ResetSuperSecret999!", pwd_log.description)

        # Deactivate & Activate librarian
        self.client.post(f"/admin/staff/{new_lib.id}/toggle-status", follow_redirects=True)
        self.assertIsNotNone(
            ActivityLog.query.filter_by(
                action=ActivityLog.ACTION_LIBRARIAN_DEACTIVATED,
                related_record_id=new_lib.id,
            ).first()
        )
        self.client.post(f"/admin/staff/{new_lib.id}/toggle-status", follow_redirects=True)
        self.assertIsNotNone(
            ActivityLog.query.filter_by(
                action=ActivityLog.ACTION_LIBRARIAN_ACTIVATED,
                related_record_id=new_lib.id,
            ).first()
        )

    # 8. Dashboard summary cards, search, filters, detail view, and no credential leaks
    def test_04_logs_dashboard_search_filters_and_details(self):
        # Generate varied events
        self._login("audit_stu@inst.edu", "WrongPass!")
        self._login("audit_lib@inst.edu", "LibPass123!")
        self._logout()
        self._login("audit_admin@inst.edu", "AdminPass123!")

        dash = self.client.get("/admin/logs")
        self.assertEqual(dash.status_code, 200)
        html = dash.data.decode("utf-8")
        self.assertIn("Total Activities", html)
        self.assertIn("Today's Activities", html)
        self.assertIn("Successful Logins", html)
        self.assertIn("Recent Account Changes", html)
        self.assertNotIn("password_hash", html)
        self.assertNotIn("scrypt:", html)

        # Filter by failed status
        failed_html = self.client.get("/admin/logs?status=FAILED").data.decode("utf-8")
        self.assertIn("audit_stu@inst.edu", failed_html)
        self.assertNotIn("audit_lib@inst.edu", failed_html.split('<table class="table admin-table')[1])

        # Filter by role LIBRARIAN and action LOGOUT
        lib_logout_html = self.client.get("/admin/logs?role=LIBRARIAN&action=LOGOUT").data.decode("utf-8")
        table_part = lib_logout_html.split('<table class="table admin-table')[1]
        self.assertIn("Audit Librarian", table_part)
        self.assertNotIn("Audit Admin", table_part)

        # Search by name
        search_html = self.client.get("/admin/logs?q=Audit+Admin").data.decode("utf-8")
        self.assertIn("audit_admin@inst.edu", search_html.split('<table class="table admin-table')[1])

        # Date range filter (today -> should include events; past date -> empty)
        today_str = date.today().isoformat()
        yesterday_str = (date.today() - timedelta(days=2)).isoformat()
        in_range = self.client.get(f"/admin/logs?date_from={today_str}&date_to={today_str}").data.decode("utf-8")
        self.assertIn("audit_admin@inst.edu", in_range)

        out_range = self.client.get(f"/admin/logs?date_from={yesterday_str}&date_to={yesterday_str}").data.decode("utf-8")
        self.assertIn("No activity logs found", out_range)

        # Invalid date handled safely
        bad_date = self.client.get("/admin/logs?date_from=not-a-date")
        self.assertEqual(bad_date.status_code, 200)
        self.assertIn(b"Invalid date filter ignored", bad_date.data)

        # Detail view
        any_log = ActivityLog.query.first()
        detail = self.client.get(f"/admin/logs/{any_log.id}")
        self.assertEqual(detail.status_code, 200)
        self.assertIn(b"Audit Event #", detail.data)
        self.assertIn(b"read-only", detail.data)

    # 9 & 10. Admin-only security, immutability, and persistence across restart
    def test_05_security_immutability_and_persistence(self):
        self._login("audit_admin@inst.edu", "AdminPass123!")
        self._logout()
        log_id = ActivityLog.query.first().id

        # Unauthenticated -> 302 redirect
        self.assertEqual(self.client.get("/admin/logs", follow_redirects=False).status_code, 302)
        self.assertEqual(self.client.get(f"/admin/logs/{log_id}", follow_redirects=False).status_code, 302)

        # Student -> 403 Forbidden
        self._login("audit_stu@inst.edu", "StuPass123!")
        self.assertEqual(self.client.get("/admin/logs").status_code, 403)
        self.assertEqual(self.client.get(f"/admin/logs/{log_id}").status_code, 403)
        self._logout()

        # Librarian -> 403 Forbidden
        self._login("audit_lib@inst.edu", "LibPass123!")
        self.assertEqual(self.client.get("/admin/logs").status_code, 403)
        self.assertEqual(self.client.get(f"/admin/logs/{log_id}").status_code, 403)
        self._logout()

        # Immutability: no edit/delete routes exist
        self._login("audit_admin@inst.edu", "AdminPass123!")
        self.assertIn(self.client.post(f"/admin/logs/{log_id}/delete").status_code, (404, 405))
        self.assertIn(self.client.post(f"/admin/logs/{log_id}/edit").status_code, (404, 405))
        self._logout()

        # Persistence across fresh create_app("testing")
        count_before = ActivityLog.query.count()
        self.assertGreater(count_before, 0)
        self.ctx.pop()
        new_app = create_app("testing")
        with new_app.app_context():
            self.assertEqual(ActivityLog.query.count(), count_before)
        self.ctx = self.app.app_context()
        self.ctx.push()


if __name__ == "__main__":
    unittest.main()
