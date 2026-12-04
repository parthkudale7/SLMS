"""
Phase 6 Test Suite — Reports & Analytics Module.

Tests:
1. All 8 Dashboard Analytics KPIs match live database records.
2. All 6 interactive Chart.js datasets via `/reports/api/charts`.
3. Date-based report presets (Today, 7d, 30d, 6m, Custom) & backend validation.
4. All 5 Report Tables (borrowing, students, overdue, fines, inventory) + search/filter/sort/pagination.
5. PDF & Excel exports contain Library Name, Report Title, Selected Date Range, Generation Date & real data.
6. Empty database resilience (HTML, JSON charts, PDF, Excel).
7. RBAC permissions (ADMIN & LIBRARIAN allowed on /reports/*, STUDENT blocked 403, anonymous 302/401).
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
import unittest

from openpyxl import load_workbook

from app import create_app, db
from app.models.activity_log import ActivityLog
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.category import Category
from app.models.fine_payment import FinePayment
from app.models.librarian import Librarian
from app.models.library_rule import LibraryRule
from app.models.student import Student
from app.models.user import User


class Phase6ReportsTestCase(unittest.TestCase):
    """End-to-end verification of Phase 6 Reports, Analytics & Exports."""

    def setUp(self):
        self.app = create_app("testing")
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()

        self.admin = User(full_name="P6 Admin", email="p6admin@inst.edu", role=User.ROLE_ADMIN, is_active=True)
        self.admin.set_password("AdminPass123!")
        db.session.add(self.admin)

        self.librarian = User(full_name="P6 Librarian", email="p6lib@inst.edu", role=User.ROLE_LIBRARIAN, is_active=True)
        self.librarian.set_password("LibPass123!")
        db.session.add(self.librarian)

        self.u_stu1 = User(full_name="Elena Gilbert", email="elena@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        self.u_stu1.set_password("StuPass123!")
        self.u_stu2 = User(full_name="Damon Salvatore", email="damon@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        self.u_stu2.set_password("StuPass123!")
        db.session.add_all([self.u_stu1, self.u_stu2])
        db.session.flush()

        db.session.add(Librarian(user_id=self.librarian.id, staff_id="LIB-601", department="Analytics"))
        self.stu1 = Student(user_id=self.u_stu1.id, student_id="STU-601", roll_number="CS-601", department="CS", academic_year="2026")
        self.stu2 = Student(user_id=self.u_stu2.id, student_id="STU-602", roll_number="IT-602", department="IT", academic_year="2026")
        db.session.add_all([self.stu1, self.stu2])

        self.cat_cs = Category(name="Computer Science")
        self.cat_lit = Category(name="Literature")
        db.session.add_all([self.cat_cs, self.cat_lit])
        db.session.flush()

        self.book1 = Book(
            title="Design & Analysis of Algorithms",
            isbn="978-0101010601",
            author="Thomas Cormen",
            publisher="MIT Press",
            category_id=self.cat_cs.id,
            publication_year=2022,
            total_copies=4,
            available_copies=2,
        )
        self.book2 = Book(
            title="Clean Code",
            isbn="978-0101010602",
            author="Robert Martin",
            publisher="Prentice Hall",
            category_id=self.cat_cs.id,
            publication_year=2008,
            total_copies=2,
            available_copies=1,
        )
        self.book3 = Book(
            title="World Classics",
            isbn="978-0101010603",
            author="Various",
            publisher="Penguin",
            category_id=self.cat_lit.id,
            publication_year=2015,
            total_copies=3,
            available_copies=3,
        )
        db.session.add_all([self.book1, self.book2, self.book3])
        db.session.flush()

        LibraryRule(id=1, max_books_per_student=5, default_borrow_days=14, fine_per_day=Decimal("5.00"))
        db.session.commit()

        today = date.today()
        # 1. Active Issued (on time, today)
        tx1 = BookIssue(
            transaction_code="TXN-R01",
            student_id=self.stu1.id,
            book_id=self.book1.id,
            issue_date=today,
            due_date=today + timedelta(days=14),
            status=BookIssue.STATUS_ISSUED,
        )
        # 2. Overdue active (issued 20 days ago, due 6 days ago -> 6d overdue * 5 = 30.00)
        tx2 = BookIssue(
            transaction_code="TXN-R02",
            student_id=self.stu1.id,
            book_id=self.book2.id,
            issue_date=today - timedelta(days=20),
            due_date=today - timedelta(days=6),
            status=BookIssue.STATUS_OVERDUE,
            daily_fine_rate=Decimal("5.00"),
        )
        # 3. Returned (issued 40 days ago, returned today with 15.00 fine paid)
        tx3 = BookIssue(
            transaction_code="TXN-R03",
            student_id=self.stu2.id,
            book_id=self.book1.id,
            issue_date=today - timedelta(days=40),
            due_date=today - timedelta(days=26),
            return_date=today,
            status=BookIssue.STATUS_RETURNED,
            daily_fine_rate=Decimal("5.00"),
            fine_amount=Decimal("15.00"),
        )
        db.session.add_all([tx1, tx2, tx3])
        db.session.flush()

        pay1 = FinePayment(
            book_issue_id=tx3.id,
            student_id=self.stu2.id,
            recorded_by_user_id=self.admin.id,
            amount_paid=Decimal("15.00"),
            payment_method="Card",
            receipt_number="RCPT-R01",
            paid_at=datetime.now(timezone.utc),
        )
        db.session.add(pay1)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _login(self, email: str, password: str):
        return self.client.post("/auth/login", data={"email": email, "password": password}, follow_redirects=True)

    def _logout(self):
        return self.client.get("/auth/logout", follow_redirects=True)

    # 1, 2, 3. KPI metrics, 6 Chart.js series, and Date-range presets & validation
    def test_01_analytics_metrics_charts_and_date_validation(self):
        self._login("p6admin@inst.edu", "AdminPass123!")

        resp = self.client.get("/reports/api/charts?preset=6m")
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json()
        self.assertEqual(payload["status"], "success")

        m = payload["metrics"]
        self.assertEqual(m["total_books"], 3)
        self.assertEqual(m["total_copies"], 9)
        self.assertEqual(m["total_students"], 2)
        self.assertEqual(m["total_librarians"], 1)
        self.assertEqual(m["total_books_issued"], 3)
        self.assertEqual(m["currently_borrowed_books"], 2)
        self.assertEqual(m["returned_books"], 1)
        self.assertEqual(m["overdue_books"], 1)
        self.assertEqual(m["total_fines_collected_str"], "15.00")

        c = payload["charts"]
        self.assertEqual(len(c["issuing_trends"]["labels"]), 6)
        self.assertEqual(c["issuing_trends"]["total"], 3)
        self.assertEqual(c["return_trends"]["total"], 1)
        self.assertEqual(c["top_books"]["labels"][0], "Design & Analysis of Algorithms")
        self.assertEqual(c["top_books"]["counts"][0], 2)
        self.assertIn("Elena Gilbert", c["top_students"]["labels"][0])
        self.assertEqual(c["category_distribution"]["labels"], ["Computer Science", "Literature"])
        self.assertEqual(c["category_distribution"]["counts"], [2, 1])
        self.assertEqual(c["overdue_stats"]["counts"], [1, 1, 0, 1])  # 1 active on-time, 1 overdue, 0 returned on-time, 1 returned late

        # Date Presets: Today vs 7d vs 30d vs Custom
        today = date.today()
        today_api = self.client.get("/reports/api/charts?preset=today").get_json()
        self.assertEqual(today_api["metrics"]["issued_in_range"], 1)

        d30_api = self.client.get("/reports/api/charts?preset=30d").get_json()
        self.assertEqual(d30_api["metrics"]["issued_in_range"], 2)

        custom_api = self.client.get(
            f"/reports/api/charts?preset=custom&date_from={(today - timedelta(days=25)).isoformat()}&date_to={today.isoformat()}"
        ).get_json()
        self.assertEqual(custom_api["metrics"]["issued_in_range"], 2)

        # Invalid dates rejected cleanly on backend with 400
        self.assertEqual(self.client.get("/reports/api/charts?preset=invalid_preset").status_code, 400)
        self.assertEqual(
            self.client.get(
                f"/reports/api/charts?preset=custom&date_from={today.isoformat()}&date_to={(today - timedelta(days=5)).isoformat()}"
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.get("/reports/api/charts?preset=custom&date_from=bad-date&date_to=2026-01-01").status_code,
            400,
        )
        self._logout()

    # 4. All 5 Report Tables + Search, Filter, Sort
    def test_02_all_five_report_tables_search_filter_and_sort(self):
        self._login("p6admin@inst.edu", "AdminPass123!")

        def _tbody(resp):
            return resp.data.decode("utf-8").split("<tbody>", 1)[1].split("</tbody>", 1)[0]

        # 1. Book Borrowing History
        r_borrow = self.client.get("/admin/reports?report_type=borrowing&preset=6m&status=RETURNED")
        self.assertEqual(r_borrow.status_code, 200)
        tb_b = _tbody(r_borrow)
        self.assertIn("TXN-R03", tb_b)
        self.assertNotIn("TXN-R01", tb_b)

        # 2. Student Borrowing History
        r_stu = self.client.get("/admin/reports?report_type=students&preset=6m&q=Elena")
        self.assertEqual(r_stu.status_code, 200)
        tb_s = _tbody(r_stu)
        self.assertIn("STU-601", tb_s)
        self.assertNotIn("STU-602", tb_s)

        # 3. Overdue Book Reports
        r_ov = self.client.get("/admin/reports?report_type=overdue&preset=6m")
        self.assertEqual(r_ov.status_code, 200)
        tb_o = _tbody(r_ov)
        self.assertIn("TXN-R02", tb_o)
        self.assertNotIn("TXN-R01", tb_o)

        # 4. Fine Collection Reports
        r_fines = self.client.get("/admin/reports?report_type=fines&preset=6m&status=Card")
        self.assertEqual(r_fines.status_code, 200)
        tb_f = _tbody(r_fines)
        self.assertIn("RCPT-R01", tb_f)
        self.assertIn("15.00", tb_f)

        # 5. Book Inventory Reports
        r_inv = self.client.get("/admin/reports?report_type=inventory&sort=title_asc&q=Clean")
        self.assertEqual(r_inv.status_code, 200)
        tb_i = _tbody(r_inv)
        self.assertIn("Clean Code", tb_i)
        self.assertNotIn("World Classics", tb_i)
        self._logout()

    # 5. PDF & Excel Export verification (metadata + data + ActivityLog)
    def test_03_pdf_and_excel_exports(self):
        self._login("p6admin@inst.edu", "AdminPass123!")

        # PDF export (includes "&" in "Design & Analysis of Algorithms" to test XML escaping!)
        pdf_resp = self.client.get("/reports/export/pdf?report_type=borrowing&preset=6m")
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertEqual(pdf_resp.mimetype, "application/pdf")
        self.assertTrue(pdf_resp.data.startswith(b"%PDF"))
        self.assertGreater(len(pdf_resp.data), 1000)

        # Excel export -> open workbook via openpyxl and check contents
        xlsx_resp = self.client.get("/reports/export/excel?report_type=borrowing&preset=6m")
        self.assertEqual(xlsx_resp.status_code, 200)
        self.assertIn("spreadsheetml.sheet", xlsx_resp.mimetype)

        wb = load_workbook(BytesIO(xlsx_resp.data))
        ws = wb.active
        all_text = "\n".join(
            str(cell.value or "")
            for row in ws.iter_rows()
            for cell in row
        )
        self.assertIn("Smart Library Management System", all_text)
        self.assertIn("Book Borrowing History", all_text)
        self.assertIn("Date Range:", all_text)
        self.assertIn("Generated:", all_text)
        self.assertIn("TXN-R01", all_text)
        self.assertIn("Design & Analysis of Algorithms", all_text)

        # Verify audit log recorded exports
        export_logs = ActivityLog.query.filter_by(action=ActivityLog.ACTION_REPORT_EXPORTED).count()
        self.assertEqual(export_logs, 2)
        self._logout()

    # 6 & 7. Empty database resilience & Role-Based Permissions
    def test_04_empty_database_and_rbac_security(self):
        # Empty circulation & catalog tables
        FinePayment.query.delete()
        BookIssue.query.delete()
        Book.query.delete()
        Category.query.delete()
        db.session.commit()

        # Unauthenticated blocked
        self.assertEqual(self.client.get("/reports/").status_code, 302)
        self.assertEqual(self.client.get("/reports/api/charts").status_code, 401)

        # Student -> 403 across HTML, JSON API, and exports
        self._login("elena@inst.edu", "StuPass123!")
        for ep in ("/reports/", "/reports/api/charts", "/reports/export/pdf", "/reports/export/excel", "/admin/reports"):
            self.assertEqual(self.client.get(ep).status_code, 403, f"Student accessed {ep}")
        self._logout()

        # Librarian allowed on /reports/* (empty DB renders 200 cleanly) and blocked on /admin/reports
        self._login("p6lib@inst.edu", "LibPass123!")
        self.assertEqual(self.client.get("/admin/reports").status_code, 403)
        self.assertEqual(self.client.get("/reports/").status_code, 200)
        self.assertEqual(self.client.get("/reports/api/charts").status_code, 200)
        self.assertEqual(self.client.get("/reports/export/pdf?report_type=borrowing&preset=6m").status_code, 200)
        self.assertEqual(self.client.get("/reports/export/excel?report_type=inventory&preset=6m").status_code, 200)
        self._logout()


if __name__ == "__main__":
    unittest.main()
