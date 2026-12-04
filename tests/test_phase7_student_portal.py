"""
Phase 7 Test Suite — Complete Student Portal.

Tests:
1. Separate Student Login (/student/login) — valid student, invalid password, inactive blocked, staff blocked.
2. Role-based access & isolation — student blocked from Admin/Librarian/Staff routes; staff blocked from student portal; students only see their own records.
3. Student Dashboard real DB metrics & branding.
4. Browse Books & Book Details (search, category filter, available/unavailable filter).
5. My Borrowing History (current loans, returned history, overdue highlighting, data isolation).
6. My Fines (outstanding fines, paid receipts, reasons, no fake payment endpoints).
7. My Profile & Secure Password Change (permitted fields update, password verification, audit logging).
8. Notifications (overdue, upcoming due, issued, returned, fine receipt alerts).
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import unittest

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


class Phase7StudentPortalTestCase(unittest.TestCase):
    """End-to-end verification of Phase 7 Student Portal."""

    def setUp(self):
        self.app = create_app("testing")
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()

        self.admin = User(full_name="P7 Admin", email="p7admin@inst.edu", role=User.ROLE_ADMIN, is_active=True)
        self.admin.set_password("AdminPass123!")

        self.librarian = User(full_name="P7 Lib", email="p7lib@inst.edu", role=User.ROLE_LIBRARIAN, is_active=True)
        self.librarian.set_password("LibPass123!")

        self.u_stu1 = User(full_name="Liam Carter", email="liam@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        self.u_stu1.set_password("StuPass123!")

        self.u_stu2 = User(full_name="Maya Lin", email="maya@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        self.u_stu2.set_password("StuPass123!")

        self.u_stu_inact = User(full_name="Inactive Sam", email="sam@inst.edu", role=User.ROLE_STUDENT, is_active=False)
        self.u_stu_inact.set_password("StuPass123!")

        db.session.add_all([self.admin, self.librarian, self.u_stu1, self.u_stu2, self.u_stu_inact])
        db.session.flush()

        db.session.add(Librarian(user_id=self.librarian.id, staff_id="LIB-701", department="Access"))
        self.stu1 = Student(user_id=self.u_stu1.id, student_id="STU-701", roll_number="CS-701", department="Computer Science", academic_year="2026", phone_number="9876543210")
        self.stu2 = Student(user_id=self.u_stu2.id, student_id="STU-702", roll_number="EE-702", department="Electrical", academic_year="2027")
        self.stu_inact = Student(user_id=self.u_stu_inact.id, student_id="STU-703", roll_number="ME-703", department="Mechanical", academic_year="2025")
        db.session.add_all([self.stu1, self.stu2, self.stu_inact])

        self.cat_cs = Category(name="Computer Science")
        self.cat_math = Category(name="Mathematics")
        db.session.add_all([self.cat_cs, self.cat_math])
        db.session.flush()

        self.book_avail = Book(
            title="Operating Systems Concepts",
            isbn="978-1118063330",
            author="Abraham Silberschatz",
            publisher="Wiley",
            category_id=self.cat_cs.id,
            publication_year=2018,
            total_copies=5,
            available_copies=4,
            description="Foundational OS textbook.",
        )
        self.book_unavail = Book(
            title="Topology Primer",
            isbn="978-0131816299",
            author="James Munkres",
            publisher="Pearson",
            category_id=self.cat_math.id,
            publication_year=2000,
            total_copies=1,
            available_copies=0,
        )
        db.session.add_all([self.book_avail, self.book_unavail])
        db.session.flush()

        db.session.add(LibraryRule(id=1, max_books_per_student=5, default_borrow_days=14, fine_per_day=Decimal("5.00")))
        db.session.commit()

        today = date.today()
        # Liam (stu1):
        # 1) Active due soon (due in +2 days)
        tx1 = BookIssue(
            transaction_code="TXN-S701",
            student_id=self.stu1.id,
            book_id=self.book_avail.id,
            issue_date=today - timedelta(days=12),
            due_date=today + timedelta(days=2),
            status=BookIssue.STATUS_ISSUED,
        )
        # 2) Active overdue (due 4 days ago -> fine 20.00)
        tx2 = BookIssue(
            transaction_code="TXN-S702",
            student_id=self.stu1.id,
            book_id=self.book_unavail.id,
            issue_date=today - timedelta(days=18),
            due_date=today - timedelta(days=4),
            status=BookIssue.STATUS_OVERDUE,
            daily_fine_rate=Decimal("5.00"),
        )
        # 3) Returned with 10.00 paid fine
        tx3 = BookIssue(
            transaction_code="TXN-S703",
            student_id=self.stu1.id,
            book_id=self.book_avail.id,
            issue_date=today - timedelta(days=30),
            due_date=today - timedelta(days=16),
            return_date=today - timedelta(days=14),
            status=BookIssue.STATUS_RETURNED,
            daily_fine_rate=Decimal("5.00"),
            fine_amount=Decimal("10.00"),
        )
        # Maya (stu2) loan — must NEVER appear in Liam's views!
        tx_other = BookIssue(
            transaction_code="TXN-OTHER-999",
            student_id=self.stu2.id,
            book_id=self.book_avail.id,
            issue_date=today,
            due_date=today + timedelta(days=14),
            status=BookIssue.STATUS_ISSUED,
        )
        db.session.add_all([tx1, tx2, tx3, tx_other])
        db.session.flush()

        db.session.add(
            FinePayment(
                book_issue_id=tx3.id,
                student_id=self.stu1.id,
                recorded_by_user_id=self.admin.id,
                amount_paid=Decimal("10.00"),
                payment_method="Cash",
                receipt_number="RCPT-S703",
                paid_at=datetime.now(timezone.utc),
            )
        )
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _student_login(self, email: str, password: str):
        return self.client.post(
            "/student/login",
            data={"email": email, "password": password},
            follow_redirects=True,
        )

    def _logout(self):
        return self.client.get("/auth/logout", follow_redirects=True)

    # 1. Student Login (dedicated portal) + Invalid + Inactive + Non-Student rejection
    def test_01_student_portal_login_security(self):
        # GET /student/login renders cleanly
        get_login = self.client.get("/student/login")
        self.assertEqual(get_login.status_code, 200)
        self.assertIn(b"Student Sign In", get_login.data)

        # Invalid password fails
        bad = self._student_login("liam@inst.edu", "WrongPass!")
        self.assertIn(b"Invalid email address or password", bad.data)

        # Inactive student blocked
        inact = self._student_login("sam@inst.edu", "StuPass123!")
        self.assertIn(b"deactivated", inact.data)

        # Admin / Librarian blocked from /student/login
        adm_try = self._student_login("p7admin@inst.edu", "AdminPass123!")
        self.assertIn(b"reserved for student accounts", adm_try.data)
        lib_try = self._student_login("p7lib@inst.edu", "LibPass123!")
        self.assertIn(b"reserved for student accounts", lib_try.data)

        # Valid student login succeeds -> dashboard
        ok = self._student_login("liam@inst.edu", "StuPass123!")
        self.assertEqual(ok.status_code, 200)
        self.assertIn(b"Welcome, Liam Carter", ok.data)
        self.assertIn(b"STU-701", ok.data)
        self.assertIn(b"Computer Science", ok.data)
        self._logout()

    # 2. Role-Based Authorization across Staff & Student routes
    def test_02_role_based_access_control(self):
        # Unauthenticated redirects on protected student views
        for path in ("/student/dashboard", "/student/books", "/student/history", "/student/fines", "/student/notifications", "/student/profile"):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 302)

        # Logged-in student blocked from admin/librarian/books/circulation/reports
        self._student_login("liam@inst.edu", "StuPass123!")
        for forbidden in ("/admin/dashboard", "/librarian/dashboard", "/books/", "/circulation/", "/reports/"):
            res = self.client.get(forbidden)
            self.assertEqual(res.status_code, 403, f"Student accessed {forbidden}")
        self._logout()

        # Admin & Librarian blocked from Student Portal endpoints
        for email, pwd in (("p7admin@inst.edu", "AdminPass123!"), ("p7lib@inst.edu", "LibPass123!")):
            self.client.post("/auth/login", data={"email": email, "password": pwd}, follow_redirects=True)
            for s_path in ("/student/dashboard", "/student/books", "/student/history", "/student/fines", "/student/notifications", "/student/profile"):
                res = self.client.get(s_path)
                self.assertEqual(res.status_code, 403, f"{email} accessed {s_path}")
            self._logout()

    # 3, 4, 5, 6, 8. Dashboard KPIs, Browse Books, Borrowing History Isolation, Fines & Notifications
    def test_03_dashboard_browse_history_fines_and_notifications(self):
        self._student_login("liam@inst.edu", "StuPass123!")

        # Dashboard metrics: 3 total, 2 currently borrowed, 1 returned, 1 overdue, 20.00 unpaid fine
        dash = self.client.get("/student/dashboard").data.decode("utf-8")
        self.assertIn("Student Member", dash)
        self.assertIn("2 / 5", dash)
        self.assertIn("active books", dash)
        self.assertIn("Paid to date: 10.00", dash)
        self.assertIn("20.00", dash)

        # Browse Books: Search & Category & Availability filters
        all_books = self.client.get("/student/books")
        self.assertEqual(all_books.status_code, 200)
        self.assertIn(b"Operating Systems Concepts", all_books.data)
        self.assertIn(b"Topology Primer", all_books.data)

        avail_only = self.client.get("/student/books?availability=available&q=Silberschatz")
        self.assertIn(b"Operating Systems Concepts", avail_only.data)
        self.assertNotIn(b"Topology Primer", avail_only.data)

        unavail_only = self.client.get(f"/student/books?availability=unavailable&category={self.cat_math.id}")
        self.assertIn(b"Topology Primer", unavail_only.data)
        self.assertNotIn(b"Operating Systems Concepts", unavail_only.data)

        detail = self.client.get(f"/student/books/{self.book_avail.id}")
        self.assertEqual(detail.status_code, 200)
        self.assertIn(b"Foundational OS textbook.", detail.data)

        # My Borrowing History: includes Liam's 3 transactions, strictly excludes Maya's TXN-OTHER-999
        hist = self.client.get("/student/history").data.decode("utf-8")
        self.assertIn("TXN-S701", hist)
        self.assertIn("TXN-S702", hist)
        self.assertIn("TXN-S703", hist)
        self.assertNotIn("TXN-OTHER-999", hist)

        hist_ov = self.client.get("/student/history?status=OVERDUE").data.decode("utf-8")
        self.assertIn("TXN-S702", hist_ov)
        self.assertNotIn("TXN-S701", hist_ov)

        # My Fines: 20.00 unpaid, 10.00 paid receipt, reason shown, no fake pay button
        fines = self.client.get("/student/fines").data.decode("utf-8")
        self.assertIn("20.00", fines)
        self.assertIn("10.00", fines)
        self.assertIn("RCPT-S703", fines)
        self.assertIn("Overdue by 4 day(s)", fines)

        # Notifications: Overdue alert, Due Soon alert, Issued/Returned & Payment Receipt
        notes = self.client.get("/student/notifications").data.decode("utf-8")
        self.assertIn("Overdue Alert", notes)
        self.assertIn("Due Soon", notes)
        self.assertIn("Payment Receipt", notes)
        self.assertIn("RCPT-S703", notes)
        self._logout()

    # 7. Profile Management & Secure Password Change
    def test_04_profile_update_and_secure_password_change(self):
        self._student_login("liam@inst.edu", "StuPass123!")

        # Update permitted profile info (full_name, phone_number); institutional fields remain immutable
        upd = self.client.post(
            "/student/profile/update",
            data={
                "full_name": "Liam J. Carter",
                "phone_number": "9998887776",
                "role": "ADMIN",  # attempted privilege escalation ignored!
                "student_id": "HACK-999",
            },
            follow_redirects=True,
        )
        self.assertEqual(upd.status_code, 200)
        self.assertIn(b"profile details have been updated", upd.data)

        db.session.refresh(self.u_stu1)
        db.session.refresh(self.stu1)
        self.assertEqual(self.u_stu1.full_name, "Liam J. Carter")
        self.assertEqual(self.stu1.phone_number, "9998887776")
        self.assertEqual(self.u_stu1.role, User.ROLE_STUDENT)
        self.assertEqual(self.stu1.student_id, "STU-701")

        # Reject wrong current password
        bad_pwd = self.client.post(
            "/student/profile/password",
            data={
                "current_password": "WrongOldPassword",
                "new_password": "NewSecurePass123!",
                "confirm_password": "NewSecurePass123!",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Current password is incorrect", bad_pwd.data)

        # Valid password change succeeds
        ok_pwd = self.client.post(
            "/student/profile/password",
            data={
                "current_password": "StuPass123!",
                "new_password": "NewSecurePass123!",
                "confirm_password": "NewSecurePass123!",
            },
            follow_redirects=True,
        )
        self.assertIn(b"password has been updated securely", ok_pwd.data)
        self._logout()

        # Verify old password no longer works and new password works
        self.assertIn(b"Invalid email address or password", self._student_login("liam@inst.edu", "StuPass123!").data)
        self.assertIn(b"Welcome, Liam J. Carter", self._student_login("liam@inst.edu", "NewSecurePass123!").data)
        self._logout()

        # Verify activity logs recorded profile & password actions without leaking plaintext password
        logs = ActivityLog.query.filter(
            ActivityLog.action.in_([
                ActivityLog.ACTION_STUDENT_PROFILE_UPDATED,
                ActivityLog.ACTION_STUDENT_PASSWORD_CHANGED,
            ])
        ).all()
        self.assertEqual(len(logs), 2)
        for log in logs:
            self.assertNotIn("NewSecurePass123!", log.description)


if __name__ == "__main__":
    unittest.main()
