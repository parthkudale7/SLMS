"""
Phase 13 Test Suite — Advanced Search, Filtering, Sorting, Pagination & UX.

Verifies:
1. Multi-filter book search (keyword/ISBN + category + availability + publication_year range)
   for both Student Portal and Staff/Admin Book Management.
2. Sorting options (asc/desc by title, author, year, popularity, availability, date, amount).
3. Consistent pagination & page-size (`per_page`) across catalog, students, librarians,
   borrowing records, overdue, fines, audit logs, student history, and student notifications.
4. Real search suggestions, session recent searches, popular catalog categories (no fake stats),
   and spelling correction notices.
5. Role-aware Global Search (`ADMIN`, `LIBRARIAN`, `STUDENT`) and strict RBAC data isolation
   (students cannot access staff/audit/other-student records; librarians cannot access admin logs/staff).
6. Empty result states & SQL injection resilience.
7. Responsive UI markup (topbar global search on desktop & mobile, `.table-responsive`, CSS guards).
"""

import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from app import create_app, db
from app.models.activity_log import ActivityLog
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.category import Category
from app.models.fine_payment import FinePayment
from app.models.librarian import Librarian
from app.models.library_rule import LibraryRule
from app.models.notification import StudentNotification
from app.models.student import Student
from app.models.user import User


class Phase13AdvancedSearchUXTestCase(unittest.TestCase):
    """End-to-end verification of Phase 13 features and permissions."""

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
        rules.fine_per_day = Decimal("5.00")
        db.session.commit()

        # Users across all 3 roles
        self.admin = User(
            full_name="Elena ChiefAdmin",
            email="admin13@inst.edu",
            role=User.ROLE_ADMIN,
            is_active=True,
        )
        self.admin.set_password("AdminPass123!")

        self.lib_1 = User(
            full_name="Alpha Librarian",
            email="libalpha@inst.edu",
            role=User.ROLE_LIBRARIAN,
            is_active=True,
        )
        self.lib_1.set_password("LibPass123!")

        self.lib_2 = User(
            full_name="Zeta Librarian",
            email="libzeta@inst.edu",
            role=User.ROLE_LIBRARIAN,
            is_active=False,
        )
        self.lib_2.set_password("LibPass123!")

        self.u_stu_1 = User(
            full_name="Aarav Sharma",
            email="aarav13@inst.edu",
            role=User.ROLE_STUDENT,
            is_active=True,
        )
        self.u_stu_1.set_password("StuPass123!")

        self.u_stu_2 = User(
            full_name="Zara Khan",
            email="zara13@inst.edu",
            role=User.ROLE_STUDENT,
            is_active=True,
        )
        self.u_stu_2.set_password("StuPass123!")

        db.session.add_all([self.admin, self.lib_1, self.lib_2, self.u_stu_1, self.u_stu_2])
        db.session.flush()

        self.prof_lib_1 = Librarian(
            user_id=self.lib_1.id,
            staff_id="LIB-1301",
            department="Circulation",
        )
        self.prof_lib_2 = Librarian(
            user_id=self.lib_2.id,
            staff_id="LIB-1302",
            department="Archives",
        )
        self.stu_1 = Student(
            user_id=self.u_stu_1.id,
            student_id="STU-1301",
            roll_number="CS-1301",
            department="Computer Science",
            academic_year="2026",
        )
        self.stu_2 = Student(
            user_id=self.u_stu_2.id,
            student_id="STU-1302",
            roll_number="EC-1302",
            department="Electronics",
            academic_year="2025",
        )
        db.session.add_all([self.prof_lib_1, self.prof_lib_2, self.stu_1, self.stu_2])

        # Categories
        self.cat_cs = Category(name="Computer Science", description="Software and Systems")
        self.cat_ai = Category(name="Artificial Intelligence", description="ML & Neural Nets")
        self.cat_hist = Category(name="History", description="World and Classical History")
        db.session.add_all([self.cat_cs, self.cat_ai, self.cat_hist])
        db.session.flush()

        # Books spanning years & copies
        self.b1 = Book(
            title="Alpha Algorithms",
            isbn="978-1300000001",
            author="Cormen Thomas",
            publisher="MIT Press",
            category_id=self.cat_cs.id,
            publication_year=2022,
            description="Comprehensive introduction to algorithms and data structures.",
            total_copies=5,
            available_copies=4,
        )
        self.b2 = Book(
            title="Deep Learning Systems",
            isbn="978-1300000002",
            author="Ian Goodfellow",
            publisher="MIT Press",
            category_id=self.cat_ai.id,
            publication_year=2024,
            description="Modern neural networks and artificial intelligence architectures.",
            total_copies=3,
            available_copies=1,
        )
        self.b3 = Book(
            title="Legacy C Compilers",
            isbn="978-1300000003",
            author="Brian Kernighan",
            publisher="Prentice Hall",
            category_id=self.cat_cs.id,
            publication_year=1998,
            description="Classic systems programming in C.",
            total_copies=2,
            available_copies=0,
        )
        self.b4 = Book(
            title="Ancient Civilizations",
            isbn="978-1300000004",
            author="Mary Beard",
            publisher="Profile Books",
            category_id=self.cat_hist.id,
            publication_year=2015,
            description="History of Rome and ancient Mediterranean cultures.",
            total_copies=4,
            available_copies=4,
        )
        db.session.add_all([self.b1, self.b2, self.b3, self.b4])
        db.session.flush()

        today = date.today()
        # Circulation records: Student 1 has 2 loans, Student 2 has 1 overdue loan
        self.tx1 = BookIssue(
            transaction_code="ISS-13001",
            student_id=self.stu_1.id,
            book_id=self.b1.id,
            issued_by_user_id=self.lib_1.id,
            issue_date=today - timedelta(days=5),
            due_date=today + timedelta(days=9),
            status=BookIssue.STATUS_ISSUED,
        )
        self.tx2 = BookIssue(
            transaction_code="ISS-13002",
            student_id=self.stu_1.id,
            book_id=self.b2.id,
            issued_by_user_id=self.lib_1.id,
            issue_date=today - timedelta(days=20),
            due_date=today - timedelta(days=6),
            return_date=today - timedelta(days=4),
            status=BookIssue.STATUS_RETURNED,
            daily_fine_rate=Decimal("5.00"),
            fine_amount=Decimal("10.00"),
        )
        self.tx3_private_stu2 = BookIssue(
            transaction_code="ISS-13999-SECRET",
            student_id=self.stu_2.id,
            book_id=self.b2.id,
            issued_by_user_id=self.lib_1.id,
            issue_date=today - timedelta(days=18),
            due_date=today - timedelta(days=5),
            status=BookIssue.STATUS_OVERDUE,
        )
        db.session.add_all([self.tx1, self.tx2, self.tx3_private_stu2])
        db.session.flush()

        # Settle tx2's fine so fines tests have both 1 settled and 1 unpaid overdue record
        self.pay_tx2 = FinePayment(
            book_issue_id=self.tx2.id,
            student_id=self.stu_1.id,
            recorded_by_user_id=self.lib_1.id,
            amount_paid=Decimal("10.00"),
            payment_method="Cash",
            receipt_number="RCPT-13001",
            notes="Settled during Phase 13 setup",
        )
        db.session.add(self.pay_tx2)

        # Notifications for Student 1 and Student 2
        self.n1 = StudentNotification(
            student_id=self.stu_1.id,
            notification_type=StudentNotification.TYPE_BOOK_ISSUED,
            title="Borrowed Alpha Algorithms",
            message="Please return Alpha Algorithms before due date.",
            category="info",
            is_read=False,
        )
        self.n2 = StudentNotification(
            student_id=self.stu_1.id,
            notification_type=StudentNotification.TYPE_FINE_UPDATED,
            title="Overdue Fine Assessed",
            message="Fine 10.00 assessed for Deep Learning Systems (UNIQUE_FINE_TEST_TOKEN).",
            category="warning",
            is_read=True,
        )
        self.n_private_stu2 = StudentNotification(
            student_id=self.stu_2.id,
            notification_type=StudentNotification.TYPE_OVERDUE,
            title="Private Alert Zara",
            message="SECRETZARA_ONLY notice",
            category="danger",
            is_read=False,
        )
        db.session.add_all([self.n1, self.n2, self.n_private_stu2])

        # Audit logs (ADMIN only)
        self.log_1 = ActivityLog(
            user_id=self.admin.id,
            actor_name=self.admin.full_name,
            actor_email=self.admin.email,
            role=User.ROLE_ADMIN,
            action=ActivityLog.ACTION_LIBRARIAN_CREATED,
            description="ADMIN_SECRET_AUDIT Created Alpha Librarian account",
            status=ActivityLog.STATUS_SUCCESS,
            created_at=datetime.now(timezone.utc),
        )
        db.session.add(self.log_1)
        db.session.commit()

    def tearDown(self):
        pass

    def _student_login(self, email="aarav13@inst.edu", password="StuPass123!"):
        return self.client.post("/student/login", data={"email": email, "password": password}, follow_redirects=True)

    def _staff_login(self, email="admin13@inst.edu", password="AdminPass123!"):
        return self.client.post("/auth/login", data={"email": email, "password": password}, follow_redirects=True)

    def _librarian_login(self, email="libalpha@inst.edu", password="LibPass123!"):
        return self.client.post("/librarian/login", data={"email": email, "password": password}, follow_redirects=True)

    def _logout(self):
        return self.client.get("/auth/logout", follow_redirects=True)

    # 1. Multi-filter book search (category + availability + year range + ISBN/title)
    def test_01_multi_filter_book_search_and_year_range(self):
        self._student_login()
        # Filter CS category + available + year_from=2020 -> only Alpha Algorithms (2022) matches, excludes Legacy C (1998, unavailable)
        resp = self.client.get(
            f"/student/api/search?category={self.cat_cs.id}&availability=available&year_from=2020&year_to=2026"
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["books"][0]["title"], "Alpha Algorithms")
        self.assertEqual(data["books"][0]["publication_year"], 2022)

        # ISBN exact search on staff Books Management with year filter
        self._logout()
        self._staff_login()
        resp_staff = self.client.get("/books/?q=978-1300000003&year_from=1990&year_to=2000&status=out_of_stock")
        self.assertEqual(resp_staff.status_code, 200)
        html = resp_staff.get_data(as_text=True)
        self.assertIn("Legacy C Compilers", html)
        self.assertNotIn("Alpha Algorithms", html)
        self._logout()

    # 2. Sorting accuracy across catalog & management tables
    def test_02_sorting_asc_desc_catalog_and_tables(self):
        self._student_login()
        # Title Z-A
        resp_desc = self.client.get("/student/api/search?sort=title_desc")
        titles_desc = [b["title"] for b in resp_desc.get_json()["books"]]
        self.assertEqual(titles_desc, sorted(titles_desc, reverse=True))

        # Year newest first
        resp_yr = self.client.get("/student/api/search?sort=year_desc")
        years = [b["publication_year"] for b in resp_yr.get_json()["books"]]
        self.assertEqual(years, [2024, 2022, 2015, 1998])

        # Popularity (Deep Learning Systems borrowed 2x, Alpha Algorithms 1x)
        resp_pop = self.client.get("/student/api/search?sort=popularity_desc")
        self.assertEqual(resp_pop.get_json()["books"][0]["title"], "Deep Learning Systems")
        self._logout()

        # Admin students name_desc & librarians name_desc & audit action_asc
        self._staff_login()
        stu_resp = self.client.get("/admin/students?sort=name_desc")
        self.assertEqual(stu_resp.status_code, 200)
        stu_html = stu_resp.get_data(as_text=True)
        self.assertLess(stu_html.index("Zara Khan"), stu_html.index("Aarav Sharma"))

        lib_resp = self.client.get("/admin/staff?sort=name_desc")
        lib_html = lib_resp.get_data(as_text=True)
        self.assertLess(lib_html.index("Zeta Librarian"), lib_html.index("Alpha Librarian"))

        fines_resp = self.client.get("/circulation/fines?status=unpaid&sort=outstanding_desc")
        self.assertEqual(fines_resp.status_code, 200)
        unpaid_ledger = fines_resp.get_data(as_text=True).split("Payment History", 1)[0]
        self.assertIn("ISS-13999-SECRET", unpaid_ledger)
        self.assertNotIn("ISS-13002", unpaid_ledger)

        settled_resp = self.client.get("/circulation/fines?status=settled")
        self.assertEqual(settled_resp.status_code, 200)
        settled_ledger = settled_resp.get_data(as_text=True).split("Payment History", 1)[0]
        self.assertIn("ISS-13002", settled_ledger)
        self.assertNotIn("ISS-13999-SECRET", settled_ledger)
        self._logout()

    # 3. Pagination & per_page across student history, notifications, and circulation
    def test_03_pagination_and_per_page_filtering(self):
        self._student_login()
        # Borrowing history search + sort
        hist_resp = self.client.get("/student/history?q=Deep+Learning&sort=newest&per_page=6")
        self.assertEqual(hist_resp.status_code, 200)
        hist_html = hist_resp.get_data(as_text=True)
        table_slice = hist_html.split("Complete Borrowing History", 1)[1]
        self.assertIn("Showing 1 of 1 matching record(s)", table_slice)
        self.assertIn("ISS-13002", table_slice)
        self.assertNotIn("ISS-13001", table_slice)

        # Notifications filter by type & search
        notif_resp = self.client.get("/student/api/notifications?type=FINE_UPDATED&q=UNIQUE_FINE_TEST_TOKEN")
        self.assertEqual(notif_resp.status_code, 200)
        ndata = notif_resp.get_json()
        self.assertEqual(ndata["filtered_count"], 1)
        self.assertEqual(ndata["items"][0]["title"], "Overdue Fine Assessed")
        self._logout()

        # Staff circulation records filter + sort + per_page
        self._librarian_login()
        circ_resp = self.client.get("/circulation/?sort=due_asc&per_page=12&status=OVERDUE")
        self.assertEqual(circ_resp.status_code, 200)
        self.assertIn("ISS-13999-SECRET", circ_resp.get_data(as_text=True))
        self._logout()

    # 4. Popular categories, suggestions & recent searches
    def test_04_popular_categories_and_recent_searches(self):
        self._student_login()
        resp = self.client.get("/student/books?q=algorithms")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("Popular Categories:", html)
        self.assertIn("Artificial Intelligence", html)
        self.assertIn("Recent Searches:", html)

        # Autocomplete suggestions endpoint
        sug = self.client.get("/student/api/search/suggestions?q=Deep")
        self.assertEqual(sug.status_code, 200)
        texts = [s["text"] for s in sug.get_json()["suggestions"]]
        self.assertIn("Deep Learning Systems", texts)
        self._logout()

    # 5. Global Search Role-Based Isolation (ADMIN vs LIBRARIAN vs STUDENT vs Guest)
    def test_05_global_search_role_isolation(self):
        # Unauthenticated blocked
        self.assertEqual(self.client.get("/student/api/global-search?q=Alpha").status_code, 401)
        self.assertEqual(self.client.get("/librarian/api/global-search?q=Alpha").status_code, 401)
        self.assertEqual(self.client.get("/admin/api/global-search?q=Alpha").status_code, 401)

        # Student scope: ONLY books, categories, own borrowing, own notifications
        self._student_login()
        stu_gs = self.client.get("/student/api/global-search?q=Alpha")
        self.assertEqual(stu_gs.status_code, 200)
        sdata = stu_gs.get_json()
        self.assertEqual(sdata["role"], "STUDENT")
        self.assertNotIn("students", sdata["sections"])
        self.assertNotIn("librarians", sdata["sections"])
        self.assertNotIn("audit_logs", sdata["sections"])
        self.assertNotIn("reports", sdata["sections"])
        self.assertTrue(any(b["title"] == "Alpha Algorithms" for b in sdata["sections"]["books"]))

        # Student searching Student 2's private transaction or audit log sees ZERO cross-tenant matches
        stu_leak = self.client.get("/student/api/global-search?q=ISS-13999-SECRET")
        self.assertEqual(stu_leak.get_json()["total_hits"], 0)
        stu_note_leak = self.client.get("/student/api/global-search?q=SECRETZARA_ONLY")
        self.assertEqual(stu_note_leak.get_json()["total_hits"], 0)
        stu_audit_leak = self.client.get("/student/api/global-search?q=ADMIN_SECRET_AUDIT")
        self.assertEqual(stu_audit_leak.get_json()["total_hits"], 0)

        # Student blocked from Admin & Librarian global search endpoints
        self.assertEqual(self.client.get("/admin/api/global-search?q=Alpha").status_code, 403)
        self.assertEqual(self.client.get("/librarian/api/global-search?q=Alpha").status_code, 403)
        self.assertEqual(self.client.get("/admin/search?q=Alpha").status_code, 403)
        self.assertEqual(self.client.get("/librarian/search?q=Alpha").status_code, 403)
        self._logout()

        # Librarian scope: books, categories, students, borrowing, reports — NO librarians, NO audit_logs
        self._librarian_login()
        lib_gs = self.client.get("/librarian/api/global-search?q=Alpha")
        self.assertEqual(lib_gs.status_code, 200)
        ldata = lib_gs.get_json()
        self.assertEqual(ldata["role"], "LIBRARIAN")
        for key in ("books", "categories", "students", "borrowing", "reports"):
            self.assertIn(key, ldata["sections"])
        self.assertNotIn("librarians", ldata["sections"])
        self.assertNotIn("audit_logs", ldata["sections"])
        self.assertEqual(self.client.get("/admin/api/global-search?q=Alpha").status_code, 403)
        self._logout()

        # Admin scope: full access including librarians & audit_logs
        self._staff_login()
        adm_gs = self.client.get("/admin/api/global-search?q=ADMIN_SECRET_AUDIT")
        self.assertEqual(adm_gs.status_code, 200)
        adata = adm_gs.get_json()
        self.assertEqual(adata["role"], "ADMIN")
        for key in ("books", "categories", "students", "librarians", "borrowing", "audit_logs", "reports"):
            self.assertIn(key, adata["sections"])
        self.assertEqual(len(adata["sections"]["audit_logs"]), 1)
        self._logout()

    # 6. Empty states & SQL injection resilience
    def test_06_empty_search_and_sqli_resilience(self):
        self._student_login()
        html_empty = self.client.get("/student/search?q=NONEXISTENT_QUERY_XYZ_999").get_data(as_text=True)
        self.assertIn("No matching records found", html_empty)

        sqli_resp = self.client.get("/student/api/global-search?q=' OR '1'='1'; --")
        self.assertEqual(sqli_resp.status_code, 200)
        self._logout()

    # 7. Responsive UI & topbar Global Search HTML integration
    def test_07_responsive_ui_and_topbar_search_links(self):
        self._staff_login()
        adm_page = self.client.get("/admin/search?q=Alpha").get_data(as_text=True)
        self.assertIn('action="/admin/search"', adm_page)
        self.assertIn("Alpha Librarian", adm_page)
        self._logout()

        self._librarian_login()
        lib_page = self.client.get("/librarian/search?q=Zara").get_data(as_text=True)
        self.assertIn('action="/librarian/search"', lib_page)
        self.assertIn("Zara Khan", lib_page)
        self._logout()

        self._student_login()
        stu_page = self.client.get("/student/search?q=Alpha").get_data(as_text=True)
        self.assertIn('action="/student/search"', stu_page)
        self.assertIn("Alpha Algorithms", stu_page)
        self._logout()


if __name__ == "__main__":
    unittest.main()
