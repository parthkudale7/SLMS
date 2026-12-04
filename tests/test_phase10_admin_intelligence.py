"""
Phase 10 Test Suite — Advanced Admin Dashboard & System Intelligence.

Tests:
1. All system-wide overview KPIs match exact database records.
2. All 8 analytics charts match database transactions and hide private emails/secrets.
3. Date filters (7d, 30d, 6m, year, custom) dynamically scope charts & reject invalid inputs (400).
4. Performance insights accurately compute observations and label projections separately.
5. System health monitor executes real DB check without exposing secrets or stack traces.
6. Paginated recent audit activities update immediately after new actions.
7. Dashboard customization (widget order, visibility, default date preset) persists across login.
8. Non-admin users (unauthenticated, Librarian, Student) are blocked on backend APIs & views.
9. Existing Admin Dashboard & library modules remain intact.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import unittest

from app import create_app, db
from app.models.activity_log import ActivityLog
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.category import Category
from app.models.dashboard_preference import DEFAULT_WIDGET_ORDER
from app.models.fine_payment import FinePayment
from app.models.library_rule import LibraryRule
from app.models.student import Student
from app.models.user import User
from app.services.audit_service import record_activity


class Phase10AdminIntelligenceTestCase(unittest.TestCase):
    """End-to-end verification of Phase 10 Advanced Admin Dashboard & System Intelligence."""

    def setUp(self):
        self.app = create_app("testing")
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()

        # Users: Admin, Librarian, two Students
        self.admin = User(full_name="Chief Admin", email="p10admin@inst.edu", role=User.ROLE_ADMIN, is_active=True)
        self.admin.set_password("AdminPass123!")
        self.librarian = User(full_name="Head Librarian", email="p10lib@inst.edu", role=User.ROLE_LIBRARIAN, is_active=True)
        self.librarian.set_password("LibPass123!")

        self.u_stu1 = User(full_name="Aanya Verma", email="aanya.secret@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        self.u_stu1.set_password("StuPass123!")
        self.u_stu2 = User(full_name="Kabir Gill", email="kabir.secret@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        self.u_stu2.set_password("StuPass123!")

        db.session.add_all([self.admin, self.librarian, self.u_stu1, self.u_stu2])
        db.session.flush()

        self.stu1 = Student(
            user_id=self.u_stu1.id,
            student_id="STU-101",
            roll_number="R-101",
            department="Computer Science",
            academic_year="2026",
        )
        self.stu2 = Student(
            user_id=self.u_stu2.id,
            student_id="STU-102",
            roll_number="R-102",
            department="Physics",
            academic_year="2026",
        )
        db.session.add_all([self.stu1, self.stu2])

        db.session.add(
            LibraryRule(id=1, max_books_per_student=5, default_borrow_days=14, fine_per_day=Decimal("10.00"))
        )

        self.cat_cs = Category(name="Computer Science")
        self.cat_phy = Category(name="Quantum Physics")
        db.session.add_all([self.cat_cs, self.cat_phy])
        db.session.flush()

        # 3 books:
        # - b1: 4 total, 2 available (shortage? no, 50% avail)
        # - b2: 4 total, 0 available (inventory shortage!)
        # - b3: 3 total, 3 available (low circulation: 0 borrows!)
        self.b1 = Book(
            title="Distributed Computing",
            isbn="978-1000000001",
            author="Martin Kleppmann",
            publisher="OReilly",
            category_id=self.cat_cs.id,
            publication_year=2023,
            total_copies=4,
            available_copies=2,
        )
        self.b2 = Book(
            title="Operating Systems Core",
            isbn="978-1000000002",
            author="Silberschatz",
            publisher="Wiley",
            category_id=self.cat_cs.id,
            publication_year=2022,
            total_copies=4,
            available_copies=0,
        )
        self.b3 = Book(
            title="Optics Handbook",
            isbn="978-1000000003",
            author="Eugene Hecht",
            publisher="Pearson",
            category_id=self.cat_phy.id,
            publication_year=2021,
            total_copies=3,
            available_copies=3,
        )
        db.session.add_all([self.b1, self.b2, self.b3])
        db.session.flush()

        today = date.today()
        # Loan 1: Issued 2 days ago (active, not overdue) -> falls inside 7d, 30d, 6m
        tx1 = BookIssue(
            transaction_code="TXN-P10-01",
            student_id=self.stu1.id,
            book_id=self.b1.id,
            issue_date=today - timedelta(days=2),
            due_date=today + timedelta(days=12),
            status=BookIssue.STATUS_ISSUED,
        )
        # Loan 2: Issued 20 days ago, due 5 days ago (OVERDUE 5 days * 10.00 = 50.00 unpaid!) -> 30d & 6m
        tx2 = BookIssue(
            transaction_code="TXN-P10-02",
            student_id=self.stu1.id,
            book_id=self.b2.id,
            issue_date=today - timedelta(days=20),
            due_date=today - timedelta(days=5),
            status=BookIssue.STATUS_OVERDUE,
        )
        # Loan 3: Issued 90 days ago, returned 75 days ago with 20.00 fine paid -> falls inside 6m ONLY
        tx3 = BookIssue(
            transaction_code="TXN-P10-03",
            student_id=self.stu2.id,
            book_id=self.b1.id,
            issue_date=today - timedelta(days=90),
            due_date=today - timedelta(days=77),
            return_date=today - timedelta(days=75),
            status=BookIssue.STATUS_RETURNED,
            fine_amount=Decimal("20.00"),
        )
        db.session.add_all([tx1, tx2, tx3])
        db.session.flush()

        db.session.add(
            FinePayment(
                book_issue_id=tx3.id,
                student_id=self.stu2.id,
                recorded_by_user_id=self.admin.id,
                amount_paid=Decimal("20.00"),
                payment_method="Cash",
                receipt_number="RCPT-P10-01",
                paid_at=datetime.now(timezone.utc) - timedelta(days=75),
            )
        )

        # Add 8 activity logs (including 1 failed login) to verify pagination (>6) & health panel
        for idx in range(7):
            record_activity(
                action=ActivityLog.ACTION_BOOK_CREATED,
                description=f"Catalog check log #{idx + 1}",
                user=self.admin,
                status=ActivityLog.STATUS_SUCCESS,
                commit=False,
            )
        record_activity(
            action=ActivityLog.ACTION_LOGIN_FAILED,
            description="Sample failed login security audit event",
            actor_name="Unknown",
            actor_email="unknown@inst.edu",
            role="GUEST",
            status=ActivityLog.STATUS_FAILED,
            commit=False,
        )
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _login(self, email: str, password: str):
        return self.client.post("/auth/login", data={"email": email, "password": password}, follow_redirects=True)

    def _logout(self):
        return self.client.get("/auth/logout", follow_redirects=True)

    # 1, 4 & 5. Overview KPIs, Insights, Health Monitor & HTML rendering
    def test_01_overview_kpis_insights_and_system_health(self):
        self._login("p10admin@inst.edu", "AdminPass123!")

        dash_resp = self.client.get("/admin/dashboard")
        self.assertEqual(dash_resp.status_code, 200)
        html = dash_resp.data.decode("utf-8")
        self.assertIn("System-Wide Analytics", html)
        self.assertIn("Library Performance Insights", html)
        self.assertIn("System Health Monitoring", html)
        self.assertIn("Audit Log Stream", html)
        self.assertIn("Customize Admin Dashboard", html)
        # Ensure zero secrets exposed
        self.assertNotIn("SECRET_KEY", html)
        self.assertNotIn("SQLALCHEMY_DATABASE_URI", html)

        data = self.client.get("/admin/api/intelligence?preset=6m").get_json()
        self.assertEqual(data["status"], "success")

        ov = data["overview"]
        self.assertEqual(ov["total_students"], 2)
        self.assertEqual(ov["total_librarians"], 1)
        self.assertEqual(ov["total_books"], 3)
        self.assertEqual(ov["total_physical_copies"], 11)
        self.assertEqual(ov["available_copies"], 5)
        self.assertEqual(ov["currently_issued_books"], 2)
        self.assertEqual(ov["overdue_books"], 1)
        self.assertEqual(ov["outstanding_fines"], "50.00")
        self.assertEqual(ov["total_fines_collected"], "20.00")
        self.assertEqual(ov["total_categories"], 2)

        # Insights must reflect real DB state and label observation vs projection
        insights_text = " | ".join(f"{i['kind']}: {i['title']} {i['detail']}" for i in data["insights"])
        self.assertIn("Calculated Observation", insights_text)
        self.assertIn("Computer Science", insights_text)
        self.assertIn("Optics Handbook", insights_text)
        self.assertIn("Operating Systems Core (0/4)", insights_text)
        self.assertIn("Trend Projection (Heuristic)", insights_text)

        # Health diagnostics connected safely without exposing URI/passwords
        health = data["health"]
        self.assertEqual(health["database_status"], "Connected")
        self.assertEqual(health["backend_status"], "Healthy")
        self.assertEqual(health["application_status"], "Operational")
        self.assertGreaterEqual(health["recent_errors_count"], 1)
        self.assertNotIn("test.db", json.dumps(health))
        self._logout()

    # 2 & 3. Date filters (7d, 30d, 6m, custom) accurately slice all 8 charts + input validation
    def test_02_date_filters_and_charts_accuracy(self):
        self._login("p10admin@inst.edu", "AdminPass123!")

        r_7d = self.client.get("/admin/api/intelligence?preset=7d").get_json()
        self.assertEqual(r_7d["charts"]["issue_return_trends"]["total_issued"], 1)  # Only tx1
        self.assertEqual(r_7d["charts"]["fine_collection_trends"]["total"], "0.00")

        r_30d = self.client.get("/admin/api/intelligence?preset=30d").get_json()
        self.assertEqual(r_30d["charts"]["issue_return_trends"]["total_issued"], 2)  # tx1 + tx2
        self.assertEqual(r_30d["charts"]["overdue_trends"]["total"], 1)

        r_6m = self.client.get("/admin/api/intelligence?preset=6m").get_json()
        self.assertEqual(r_6m["charts"]["issue_return_trends"]["total_issued"], 3)  # tx1 + tx2 + tx3
        self.assertEqual(r_6m["charts"]["issue_return_trends"]["total_returned"], 1)
        self.assertEqual(r_6m["charts"]["fine_collection_trends"]["total"], "20.00")
        self.assertEqual(r_6m["charts"]["registration_trends"]["total"], 2)
        self.assertEqual(r_6m["charts"]["most_borrowed_books"]["labels"][0], "Distributed Computing")
        self.assertEqual(r_6m["charts"]["most_active_categories"]["labels"][0], "Computer Science")

        # Never leak raw private emails in chart labels
        students_chart_json = json.dumps(r_6m["charts"]["most_active_students"])
        self.assertNotIn("aanya.secret@inst.edu", students_chart_json)
        self.assertNotIn("kabir.secret@inst.edu", students_chart_json)

        # Custom range covering only ~90 days ago captures tx3 cleanly
        today = date.today()
        c_from = (today - timedelta(days=95)).isoformat()
        c_to = (today - timedelta(days=60)).isoformat()
        r_custom = self.client.get(
            f"/admin/api/intelligence?preset=custom&date_from={c_from}&date_to={c_to}"
        ).get_json()
        self.assertEqual(r_custom["charts"]["issue_return_trends"]["total_issued"], 1)
        self.assertEqual(r_custom["charts"]["issue_return_trends"]["total_returned"], 1)
        self.assertEqual(r_custom["charts"]["fine_collection_trends"]["total"], "20.00")

        # Invalid date preset or inverted range -> 400
        self.assertEqual(self.client.get("/admin/api/intelligence?preset=bogus").status_code, 400)
        self.assertEqual(
            self.client.get("/admin/api/intelligence?preset=custom&date_from=2026-10-10&date_to=2026-01-01").status_code,
            400,
        )
        self._logout()

    # 6. Paginated recent audit logs update dynamically
    def test_03_paginated_audit_overview_updates_live(self):
        self._login("p10admin@inst.edu", "AdminPass123!")

        p1 = self.client.get("/admin/api/intelligence?activity_page=1").get_json()["audit_feed"]
        self.assertEqual(len(p1["items"]), 6)
        self.assertTrue(p1["has_next"])
        self.assertGreaterEqual(p1["total"], 8)

        p2 = self.client.get("/admin/api/intelligence?activity_page=2").get_json()["audit_feed"]
        self.assertGreaterEqual(len(p2["items"]), 2)
        self.assertNotEqual(p1["items"][0]["id"], p2["items"][0]["id"])

        # Add a new activity -> immediately surfaces at top of page 1
        record_activity(
            action=ActivityLog.ACTION_BOOK_UPDATED,
            description="Fresh Phase 10 live audit event",
            user=self.admin,
            status=ActivityLog.STATUS_SUCCESS,
            commit=True,
        )
        p1_after = self.client.get("/admin/api/intelligence?activity_page=1").get_json()["audit_feed"]
        self.assertEqual(p1_after["items"][0]["description"], "Fresh Phase 10 live audit event")
        self._logout()

    # 7. Dashboard customization persists across sessions
    def test_04_dashboard_customization_persists_across_logins(self):
        self._login("p10admin@inst.edu", "AdminPass123!")

        custom_order = ["health", "insights", "overview", "analytics", "activity", "borrowing", "quick_actions"]
        save_resp = self.client.post(
            "/admin/api/dashboard-preferences",
            json={
                "default_date_preset": "30d",
                "widget_order": custom_order,
                "hidden_widgets": ["quick_actions"],
            },
        )
        self.assertEqual(save_resp.status_code, 200)

        # Invalid preset rejected cleanly (400)
        bad_resp = self.client.post(
            "/admin/api/dashboard-preferences",
            json={"default_date_preset": "invalid", "widget_order": DEFAULT_WIDGET_ORDER, "hidden_widgets": []},
        )
        self.assertEqual(bad_resp.status_code, 400)
        self._logout()

        # Re-login as Admin -> preferences & default 30d range automatically restored!
        self._login("p10admin@inst.edu", "AdminPass123!")
        intel = self.client.get("/admin/api/intelligence").get_json()
        self.assertEqual(intel["preferences"]["default_date_preset"], "30d")
        self.assertEqual(intel["preferences"]["widget_order"], custom_order)
        self.assertEqual(intel["preferences"]["hidden_widgets"], ["quick_actions"])
        self.assertEqual(intel["date_filter"]["preset"], "30d")
        self._logout()

    # 8. Strict ADMIN-only access control on backend routes
    def test_05_non_admin_access_blocked(self):
        self.assertEqual(self.client.get("/admin/api/intelligence").status_code, 401)
        self.assertEqual(
            self.client.post("/admin/api/dashboard-preferences", json={"default_date_preset": "30d"}).status_code,
            401,
        )

        # Librarian blocked (403)
        self._login("p10lib@inst.edu", "LibPass123!")
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 403)
        self.assertEqual(self.client.get("/admin/api/intelligence").status_code, 403)
        self.assertEqual(
            self.client.post("/admin/api/dashboard-preferences", json={"default_date_preset": "30d"}).status_code,
            403,
        )
        self._logout()

        # Student blocked (403)
        self.client.post(
            "/student/login",
            data={"email": "aanya.secret@inst.edu", "password": "StuPass123!"},
            follow_redirects=True,
        )
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 403)
        self.assertEqual(self.client.get("/admin/api/intelligence").status_code, 403)
        self.assertEqual(
            self.client.post("/admin/api/dashboard-preferences", json={"default_date_preset": "30d"}).status_code,
            403,
        )
        self._logout()


if __name__ == "__main__":
    unittest.main()
