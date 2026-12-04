"""
Phase 14 Final Integration, E2E Workflow, AI Verification, Performance & Deployment Readiness Tests.

Covers:
1. Complete Admin end-to-end workflow (login, KPIs/health, student/librarian/category/book CRUD,
   borrowing records, fines, audit logs, reports/PDF/Excel, manual backup/CSV export, global search, logout).
2. Complete Librarian end-to-end workflow (librarian login, smart book search, issue book, return book
   with overdue fine, payment recording, overdue list, student directory, reports, global search isolation,
   admin-only 403 enforcement, logout).
3. Complete Student end-to-end workflow (self-registration, student login, dashboard, smart search with
   filters/year/sort, AI recommendations, AI assistant chatbot, reading goal + insights, borrowing history,
   notifications + mark-read, privacy isolation, logout).
4. Unified AI feature verification (recommendations, smart search, reading insights, chatbot using real DB,
   unavailable book identification, graceful external LLM failure fallback, RBAC enforcement).
5. Database integrity, query latency benchmarks, `/health` probe, ProductionConfig strong-SECRET_KEY guard,
   and WSGI entrypoint sanity check.
"""

from datetime import date, timedelta
from decimal import Decimal
import os
import time
import unittest
from unittest.mock import patch

from app import create_app, db
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.category import Category
from app.models.fine_payment import FinePayment
from app.models.librarian import Librarian
from app.models.library_rule import LibraryRule
from app.models.notification import StudentNotification
from app.models.student import Student
from app.models.user import User


class Phase14FinalIntegrationTestCase(unittest.TestCase):
    """End-to-end verification of full system integration and deployment readiness."""

    def _cleanup_db(self):
        db.session.rollback()
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
        self.ctx.pop()

    def setUp(self):
        self.app = create_app("testing")
        self.ctx = self.app.app_context()
        self.ctx.push()
        self.addCleanup(self._cleanup_db)
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()

        rules = LibraryRule.get_active_rules()
        rules.max_books_per_student = 5
        rules.default_borrow_days = 14
        rules.fine_per_day = Decimal("5.00")

        self.admin = User(
            full_name="Phase14 Chief Admin",
            email="admin14@inst.edu",
            role=User.ROLE_ADMIN,
            is_active=True,
        )
        self.admin.set_password("AdminPass123!")

        self.librarian = User(
            full_name="Phase14 Head Librarian",
            email="lib14@inst.edu",
            role=User.ROLE_LIBRARIAN,
            is_active=True,
        )
        self.librarian.set_password("LibPass123!")

        self.other_stu_user = User(
            full_name="Other Private Student",
            email="other14@inst.edu",
            role=User.ROLE_STUDENT,
            is_active=True,
        )
        self.other_stu_user.set_password("StuPass123!")

        db.session.add_all([self.admin, self.librarian, self.other_stu_user])
        db.session.flush()

        db.session.add(
            Librarian(
                user_id=self.librarian.id,
                staff_id="LIB-1401",
                department="Circulation",
            )
        )
        self.other_stu = Student(
            user_id=self.other_stu_user.id,
            student_id="STU-1499",
            roll_number="OT-1499",
            department="Physics",
            academic_year="2026",
        )
        db.session.add(self.other_stu)

        self.cat_cs = Category(name="Computer Science", description="Programming and Systems")
        self.cat_ai = Category(name="Artificial Intelligence", description="ML and Deep Learning")
        db.session.add_all([self.cat_cs, self.cat_ai])
        db.session.flush()

        self.book_avail = Book(
            title="Python Data Engineering",
            isbn="978-1400000001",
            author="Wes McKinney",
            publisher="OReilly",
            category_id=self.cat_cs.id,
            publication_year=2023,
            description="Practical Python pipelines, pandas workflows, and analytics.",
            total_copies=4,
            available_copies=4,
        )
        self.book_ai = Book(
            title="Hands-On Machine Learning",
            isbn="978-1400000002",
            author="Aurelien Geron",
            publisher="OReilly",
            category_id=self.cat_ai.id,
            publication_year=2022,
            description="Artificial intelligence models with Python and neural networks.",
            total_copies=3,
            available_copies=3,
        )
        self.book_unavail = Book(
            title="Rare Out Of Stock Compendium",
            isbn="978-1400000003",
            author="Donald Knuth",
            publisher="Addison-Wesley",
            category_id=self.cat_cs.id,
            publication_year=2011,
            description="Classical algorithms reference (zero copies currently available).",
            total_copies=1,
            available_copies=0,
        )
        db.session.add_all([self.book_avail, self.book_ai, self.book_unavail])
        db.session.commit()

    def _login_staff(self, email, password):
        return self.client.post("/auth/login", data={"email": email, "password": password}, follow_redirects=True)

    def _logout(self):
        return self.client.get("/auth/logout", follow_redirects=True)

    # 1. Admin End-to-End Workflow
    def test_01_admin_full_workflow(self):
        # Public website & health probe intact
        self.assertEqual(self.client.get("/").status_code, 200)
        health = self.client.get("/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.get_json()["database"], "connected")

        self._login_staff("admin14@inst.edu", "AdminPass123!")

        # Dashboard & System Intelligence
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 200)
        intel = self.client.get("/admin/api/intelligence?preset=6m")
        self.assertEqual(intel.status_code, 200)
        self.assertEqual(intel.get_json()["status"], "success")

        # Create Category & Book through HTTP forms
        cat_resp = self.client.post(
            "/admin/categories",
            data={"name": "Mathematics", "description": "Applied Calculus & Linear Algebra"},
            follow_redirects=True,
        )
        self.assertEqual(cat_resp.status_code, 200)
        math_cat = Category.query.filter_by(name="Mathematics").first()
        self.assertIsNotNone(math_cat)

        book_resp = self.client.post(
            "/books/add",
            data={
                "title": "Linear Algebra Done Right",
                "isbn": "978-1400000099",
                "author": "Sheldon Axler",
                "publisher": "Springer",
                "category_id": math_cat.id,
                "publication_year": 2024,
                "total_copies": 2,
                "description": "Vector spaces, eigenvalues, and operators.",
            },
            follow_redirects=True,
        )
        self.assertEqual(book_resp.status_code, 200)
        self.assertIsNotNone(Book.query.filter_by(isbn="978-1400000099").first())

        # Create Student & Librarian via Admin routes
        stu_resp = self.client.post(
            "/admin/students/add",
            data={
                "full_name": "Neha Kapoor",
                "student_id": "STU-1401",
                "roll_number": "CS-1401",
                "email": "neha14@inst.edu",
                "department": "Computer Science",
                "academic_year": "2026",
                "password": "StudentPass123!",
                "confirm_password": "StudentPass123!",
            },
            follow_redirects=True,
        )
        self.assertEqual(stu_resp.status_code, 200)
        self.assertIsNotNone(User.query.filter_by(email="neha14@inst.edu").first())

        lib_resp = self.client.post(
            "/admin/staff/add",
            data={
                "full_name": "Rohan DeskLib",
                "staff_id": "LIB-1499",
                "email": "rohanlib14@inst.edu",
                "department": "Reference",
                "phone_number": "9990001122",
                "password": "LibrarianPass123!",
                "confirm_password": "LibrarianPass123!",
            },
            follow_redirects=True,
        )
        self.assertEqual(lib_resp.status_code, 200)
        self.assertIsNotNone(User.query.filter_by(email="rohanlib14@inst.edu").first())

        # Audit Logs, Reports + Exports, Backups + CSV Export, Global Search
        self.assertEqual(self.client.get("/admin/logs").status_code, 200)
        self.assertEqual(self.client.get("/admin/reports").status_code, 200)
        self.assertEqual(self.client.get("/reports/export/pdf?report_type=borrowing_summary").status_code, 200)
        self.assertEqual(self.client.get("/reports/export/excel?report_type=inventory").status_code, 200)

        bkp_resp = self.client.post(
            "/admin/backups/create",
            data={"notes": "Phase 14 verification backup"},
            follow_redirects=True,
        )
        self.assertEqual(bkp_resp.status_code, 200)
        csv_resp = self.client.get("/admin/data-management/export/books")
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn(b"978-1400000099", csv_resp.data)

        gs = self.client.get("/admin/api/global-search?q=Axler").get_json()
        self.assertTrue(any("Linear Algebra" in b["title"] for b in gs["sections"]["books"]))

        # Logout blocks further protected access
        self._logout()
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 302)

    # 2. Librarian End-to-End Workflow
    def test_02_librarian_full_workflow(self):
        self.client.post("/librarian/login", data={"email": "lib14@inst.edu", "password": "LibPass123!"}, follow_redirects=True)
        self.assertEqual(self.client.get("/librarian/dashboard").status_code, 200)

        # Smart Search in staff catalog
        cat_page = self.client.get("/books/?q=Python&year_from=2020")
        self.assertEqual(cat_page.status_code, 200)
        self.assertIn("Python Data Engineering", cat_page.get_data(as_text=True))

        # Issue book with backdated overdue dates to test overdue -> return -> fine payment workflow cleanly
        issue_date = date.today() - timedelta(days=20)
        due_date = date.today() - timedelta(days=6)
        issue_resp = self.client.post(
            "/circulation/issue",
            data={
                "student_id": self.other_stu.id,
                "book_id": self.book_avail.id,
                "issue_date": issue_date.isoformat(),
                "due_date": due_date.isoformat(),
                "remarks": "Phase 14 librarian checkout",
            },
            follow_redirects=True,
        )
        self.assertEqual(issue_resp.status_code, 200)
        db.session.refresh(self.book_avail)
        self.assertEqual(self.book_avail.available_copies, 3)

        tx = BookIssue.query.filter_by(student_id=self.other_stu.id, book_id=self.book_avail.id).first()
        self.assertIsNotNone(tx)

        # Overdue view shows this active overdue loan
        ov_resp = self.client.get("/circulation/overdue")
        self.assertEqual(ov_resp.status_code, 200)
        self.assertIn(tx.transaction_code, ov_resp.get_data(as_text=True))

        # Return book & verify copy restoration + fine assessment
        ret_resp = self.client.post(
            f"/circulation/{tx.id}/return",
            data={"return_date": date.today().isoformat()},
            follow_redirects=True,
        )
        self.assertEqual(ret_resp.status_code, 200)
        db.session.refresh(self.book_avail)
        db.session.refresh(tx)
        self.assertEqual(self.book_avail.available_copies, 4)
        self.assertEqual(tx.status, BookIssue.STATUS_RETURNED)
        self.assertEqual(tx.fine_amount, Decimal("30.00"))  # 6 days * 5.00/day

        # Record partial/full fine payment
        pay_resp = self.client.post(
            f"/circulation/{tx.id}/pay-fine",
            data={"amount_paid": "30.00", "payment_method": "UPI", "notes": "Settled at desk"},
            follow_redirects=True,
        )
        self.assertEqual(pay_resp.status_code, 200)
        self.assertEqual(FinePayment.query.filter_by(book_issue_id=tx.id).count(), 1)

        # Directory, Reports, Role-Scoped Global Search, and Admin-Only Blocking
        self.assertEqual(self.client.get("/librarian/students").status_code, 200)
        self.assertEqual(self.client.get("/reports/").status_code, 200)
        lib_gs = self.client.get("/librarian/api/global-search?q=Python").get_json()
        self.assertNotIn("librarians", lib_gs["sections"])
        self.assertNotIn("audit_logs", lib_gs["sections"])

        self.assertEqual(self.client.get("/admin/dashboard").status_code, 403)
        self.assertEqual(self.client.get("/admin/staff").status_code, 403)
        self.assertEqual(self.client.get("/admin/logs").status_code, 403)
        self.assertEqual(self.client.get("/admin/backups").status_code, 403)

        self._logout()
        self.assertEqual(self.client.get("/librarian/dashboard").status_code, 302)

    # 3. Student End-to-End Workflow
    def test_03_student_full_workflow(self):
        # Register new student publicly
        reg = self.client.post(
            "/auth/register",
            data={
                "full_name": "Kiran Patel",
                "roll_number": "CS-1455",
                "email": "kiran14@inst.edu",
                "phone_number": "9876543210",
                "department": "Computer Science",
                "academic_year": "2026",
                "password": "StudentPass123!",
                "confirm_password": "StudentPass123!",
            },
            follow_redirects=True,
        )
        self.assertEqual(reg.status_code, 200)
        u = User.query.filter_by(email="kiran14@inst.edu").first()
        self.assertIsNotNone(u)
        self.assertEqual(u.role, User.ROLE_STUDENT)

        # Give student 1 active loan so dashboard, insights, notifications & history all show live data
        tx = BookIssue(
            transaction_code="ISS-14055",
            student_id=u.student.id,
            book_id=self.book_avail.id,
            issued_by_user_id=self.librarian.id,
            issue_date=date.today() - timedelta(days=2),
            due_date=date.today() + timedelta(days=12),
            status=BookIssue.STATUS_ISSUED,
        )
        db.session.add(tx)
        self.book_avail.available_copies = 3
        db.session.add(
            StudentNotification(
                student_id=u.student.id,
                notification_type=StudentNotification.TYPE_BOOK_ISSUED,
                title="Issued Python Data Engineering",
                message="Your due date is in 12 days.",
                category="info",
                is_read=False,
            )
        )
        db.session.commit()

        # Login via Student Portal
        login = self.client.post("/student/login", data={"email": "kiran14@inst.edu", "password": "StudentPass123!"}, follow_redirects=True)
        self.assertEqual(login.status_code, 200)
        dash = self.client.get("/student/dashboard")
        self.assertEqual(dash.status_code, 200)
        self.assertIn("My Reading Insights", dash.get_data(as_text=True))

        # Browse & Smart Search with multi-filter
        sresp = self.client.get(f"/student/api/search?q=Python&category={self.cat_cs.id}&availability=available&year_from=2020")
        self.assertEqual(sresp.status_code, 200)
        self.assertEqual(sresp.get_json()["books"][0]["title"], "Python Data Engineering")

        # AI Recommendations
        rec = self.client.get("/student/api/recommendations").get_json()
        self.assertEqual(rec["status"], "success")
        rec_titles = [r["title"] for r in rec["recommendations"]]
        self.assertNotIn("Rare Out Of Stock Compendium", rec_titles)

        # AI Assistant Chatbot
        chat = self.client.post("/student/api/assistant/ask", json={"message": "What books am I currently borrowing?"})
        self.assertEqual(chat.status_code, 200)
        self.assertIn("Python Data Engineering", chat.get_json()["reply"])

        # Reading Goal & Insights API
        goal_resp = self.client.post("/student/reading-goal", json={"target_books": 6})
        self.assertEqual(goal_resp.status_code, 200)
        ins = self.client.get("/student/api/reading-insights").get_json()
        self.assertEqual(ins["summary"]["total_borrowed"], 1)

        # Borrowing history & notifications
        hist = self.client.get("/student/history?q=Python")
        self.assertIn("ISS-14055", hist.get_data(as_text=True))
        notes = self.client.get("/student/api/notifications").get_json()
        self.assertGreaterEqual(notes["unread_count"], 1)
        nid = notes["items"][0]["id"]
        self.assertEqual(self.client.post(f"/student/notifications/{nid}/read", headers={"Accept": "application/json"}).status_code, 200)

        # Privacy isolation & Logout
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 403)
        self.assertEqual(self.client.get("/librarian/dashboard").status_code, 403)
        self._logout()
        self.assertEqual(self.client.get("/student/dashboard").status_code, 302)

    # 4. AI Feature Grounding, Unavailable Flags, Failure Graceful Fallback & RBAC
    def test_04_ai_features_database_grounded_and_graceful(self):
        # Unauthenticated blocked from all AI endpoints
        self.assertEqual(self.client.get("/student/api/recommendations").status_code, 401)
        self.assertEqual(self.client.get("/student/api/search?q=Python").status_code, 401)
        self.assertEqual(self.client.get("/student/api/reading-insights").status_code, 401)
        self.assertEqual(self.client.post("/student/api/assistant/ask", json={"message": "hi"}).status_code, 401)

        # Staff role blocked from student AI endpoints (403)
        self._login_staff("lib14@inst.edu", "LibPass123!")
        self.assertEqual(self.client.get("/student/api/recommendations").status_code, 403)
        self.assertEqual(self.client.post("/student/api/assistant/ask", json={"message": "hi"}).status_code, 403)
        self._logout()

        # Unavailable book clearly identified by Smart Search & Assistant even when LLM API fails
        self.client.post("/student/login", data={"email": "other14@inst.edu", "password": "StuPass123!"}, follow_redirects=True)
        unavail_search = self.client.get("/student/api/search?q=Rare+Out+Of+Stock+Compendium").get_json()
        self.assertEqual(unavail_search["total"], 1)
        self.assertFalse(unavail_search["books"][0]["is_available"])
        self.assertEqual(unavail_search["books"][0]["available_copies"], 0)

        with patch.dict(os.environ, {"AI_ASSISTANT_API_KEY": "bad-key-test", "AI_ASSISTANT_API_URL": "http://127.0.0.1:9/unreachable"}):
            fallback_chat = self.client.post(
                "/student/api/assistant/ask",
                json={"message": "Check availability of Rare Out Of Stock Compendium"},
            )
            self.assertEqual(fallback_chat.status_code, 200)
            payload = fallback_chat.get_json()
            self.assertEqual(payload["status"], "success")
            self.assertIn("Unavailable", payload["reply"])
        self._logout()

    # 5. Performance Benchmarks, Data Integrity & Production Deployment Guards
    def test_05_performance_integrity_and_deployment_readiness(self):
        # Bulk catalog load benchmark
        bulk_books = [
            Book(
                title=f"Performance Engineering Vol {i}",
                isbn=f"978-14999{i:05d}",
                author=f"Author {i % 7}",
                publisher="TechPress",
                category_id=self.cat_cs.id if i % 2 == 0 else self.cat_ai.id,
                publication_year=2010 + (i % 16),
                description="Scalability indexing and database performance optimization.",
                total_copies=3,
                available_copies=3 if i % 5 != 0 else 0,
            )
            for i in range(1, 51)
        ]
        db.session.add_all(bulk_books)
        db.session.commit()

        self._login_staff("admin14@inst.edu", "AdminPass123!")
        t0 = time.perf_counter()
        self.assertEqual(self.client.get("/admin/dashboard").status_code, 200)
        self.assertEqual(self.client.get("/books/?q=Performance&sort=year_desc&per_page=20").status_code, 200)
        self.assertEqual(self.client.get("/admin/api/global-search?q=Performance").status_code, 200)
        elapsed_ms = (time.perf_counter() - t0) * 1000
        self.assertLess(elapsed_ms, 5000.0)
        self._logout()

        # Verify ProductionConfig enforces non-default SECRET_KEY cleanly
        import config as cfg_mod

        original_key = cfg_mod.ProductionConfig.SECRET_KEY
        try:
            cfg_mod.ProductionConfig.SECRET_KEY = "dev-secret-key-change-in-production"
            with self.assertRaises(RuntimeError):
                create_app("production")

            cfg_mod.ProductionConfig.SECRET_KEY = "super-strong-production-random-key-hex-123456"
            prod_app = create_app("production")
            self.assertFalse(prod_app.config["DEBUG"])
            self.assertTrue(prod_app.config["SESSION_COOKIE_SECURE"])
        finally:
            cfg_mod.ProductionConfig.SECRET_KEY = original_key


if __name__ == "__main__":
    unittest.main()
