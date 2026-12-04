"""
Phase 5 Test Suite — Complete Issue & Return Book Management System.

Covers all 14 required test scenarios:
1. Issue an available book.
2. Prevent issuing an unavailable book.
3. Return an issued book.
4. Prevent returning the same book twice.
5. Verify available copies increase and decrease accurately.
6. Verify automatic overdue detection (returned books never remain overdue).
7. Verify configurable fine calculation.
8. Record a fine payment & prevent duplicate payments.
9. Prevent inactive students from borrowing.
10. Enforce configurable borrowing limit per student.
11. Verify student borrowing history integration.
12. Verify Activity Logs integration (all 5 circulation/rule actions).
13. Verify Admin & Librarian permissions and Student 403 block.
14. Verify Admin Dashboard live circulation statistics & recent borrowing activity.
"""

from datetime import date, timedelta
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


class Phase5CirculationTestCase(unittest.TestCase):
    """End-to-end verification of Phase 5 Issue, Return, Overdue, Fines & Rules."""

    def setUp(self):
        self.app = create_app("testing")
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()

        self.admin = User(full_name="P5 Admin", email="p5admin@inst.edu", role=User.ROLE_ADMIN, is_active=True)
        self.admin.set_password("AdminPass123!")
        db.session.add(self.admin)

        self.librarian = User(full_name="P5 Librarian", email="p5lib@inst.edu", role=User.ROLE_LIBRARIAN, is_active=True)
        self.librarian.set_password("LibPass123!")
        db.session.add(self.librarian)

        self.u_active_stu = User(full_name="Active Student", email="actstu@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        self.u_active_stu.set_password("StuPass123!")
        db.session.add(self.u_active_stu)

        self.u_inactive_stu = User(full_name="Inactive Student", email="inactstu@inst.edu", role=User.ROLE_STUDENT, is_active=False)
        self.u_inactive_stu.set_password("StuPass123!")
        db.session.add(self.u_inactive_stu)

        db.session.flush()

        db.session.add(Librarian(user_id=self.librarian.id, staff_id="LIB-501", department="Circulation"))
        self.active_student = Student(
            user_id=self.u_active_stu.id,
            student_id="STU-501",
            roll_number="CS-501",
            department="Computer Science",
            academic_year="2026",
        )
        self.inactive_student = Student(
            user_id=self.u_inactive_stu.id,
            student_id="STU-502",
            roll_number="CS-502",
            department="Computer Science",
            academic_year="2026",
        )
        db.session.add_all([self.active_student, self.inactive_student])

        self.category = Category(name="Software Engineering")
        db.session.add(self.category)
        db.session.flush()

        self.book_avail = Book(
            title="Clean Code",
            isbn="978-0132350884",
            author="Robert C. Martin",
            publisher="Prentice Hall",
            category_id=self.category.id,
            publication_year=2008,
            total_copies=2,
            available_copies=2,
        )
        self.book_unavail = Book(
            title="Out Of Stock Book",
            isbn="978-0000000000",
            author="Author OOS",
            publisher="Press OOS",
            category_id=self.category.id,
            publication_year=2020,
            total_copies=1,
            available_copies=0,
        )
        self.book_extra = Book(
            title="Design Patterns",
            isbn="978-0201633610",
            author="Erich Gamma",
            publisher="Addison-Wesley",
            category_id=self.category.id,
            publication_year=1994,
            total_copies=3,
            available_copies=3,
        )
        db.session.add_all([self.book_avail, self.book_unavail, self.book_extra])
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _login(self, email: str, password: str):
        return self.client.post(
            "/auth/login",
            data={"email": email, "password": password},
            follow_redirects=True,
        )

    def _logout(self):
        return self.client.get("/auth/logout", follow_redirects=True)

    # 1, 2, 3, 4, 5. Issue available book, block unavailable, return book, block double return, copy count sync
    def test_01_issue_return_copy_invariants_and_guards(self):
        self._login("p5lib@inst.edu", "LibPass123!")

        today = date.today()
        due = today + timedelta(days=14)

        # Scenario 1: Issue an available book
        issue_resp = self.client.post(
            "/circulation/issue",
            data={
                "student_id": self.active_student.id,
                "book_id": self.book_avail.id,
                "issue_date": today.isoformat(),
                "due_date": due.isoformat(),
                "remarks": "Clean copy",
            },
            follow_redirects=True,
        )
        self.assertEqual(issue_resp.status_code, 200)
        self.assertIn(b"issued to Active Student", issue_resp.data)

        db.session.refresh(self.book_avail)
        self.assertEqual(self.book_avail.available_copies, 1)

        tx = BookIssue.query.filter_by(book_id=self.book_avail.id, student_id=self.active_student.id).first()
        self.assertIsNotNone(tx)
        self.assertTrue(tx.transaction_code.startswith("TXN-"))

        # Scenario 2: Prevent issuing unavailable book
        oos_resp = self.client.post(
            "/circulation/issue",
            data={
                "student_id": self.active_student.id,
                "book_id": self.book_unavail.id,
                "issue_date": today.isoformat(),
                "due_date": due.isoformat(),
            },
            follow_redirects=True,
        )
        self.assertIn(b"no available copies remaining", oos_resp.data)
        db.session.refresh(self.book_unavail)
        self.assertEqual(self.book_unavail.available_copies, 0)

        # Invalid dates check (due_date < issue_date rejected)
        bad_date_resp = self.client.post(
            "/circulation/issue",
            data={
                "student_id": self.active_student.id,
                "book_id": self.book_avail.id,
                "issue_date": today.isoformat(),
                "due_date": (today - timedelta(days=1)).isoformat(),
            },
            follow_redirects=True,
        )
        self.assertIn(b"Due date cannot be earlier", bad_date_resp.data)
        db.session.refresh(self.book_avail)
        self.assertEqual(self.book_avail.available_copies, 1)

        # Scenario 3: Return issued book via dedicated Return Book search + return action
        ret_search = self.client.get("/circulation/return?q=978-0132350884")
        self.assertEqual(ret_search.status_code, 200)
        self.assertIn(b"Clean Code", ret_search.data)

        ret_resp = self.client.post(
            f"/circulation/{tx.id}/return",
            data={"return_date": today.isoformat(), "remarks": "Returned intact"},
            follow_redirects=True,
        )
        self.assertEqual(ret_resp.status_code, 200)
        self.assertIn(b"returned successfully", ret_resp.data)

        db.session.refresh(tx)
        db.session.refresh(self.book_avail)
        self.assertEqual(tx.status, BookIssue.STATUS_RETURNED)
        self.assertEqual(tx.return_date, today)
        self.assertEqual(self.book_avail.available_copies, 2)

        # Scenario 4: Prevent returning the same book twice
        dup_ret = self.client.post(
            f"/circulation/{tx.id}/return",
            data={"return_date": today.isoformat()},
            follow_redirects=True,
        )
        self.assertIn(b"already been returned", dup_ret.data)
        db.session.refresh(self.book_avail)
        self.assertEqual(self.book_avail.available_copies, 2)
        self._logout()

    # 6, 7, 8. Automatic overdue detection, configurable fine rate, fine payment & duplicate protection
    def test_02_overdue_detection_configurable_fine_and_payments(self):
        self._login("p5admin@inst.edu", "AdminPass123!")

        # Configure daily fine rate to 10.00/day & max_books to 4
        rule_resp = self.client.post(
            "/admin/settings",
            data={"max_books_per_student": 4, "default_borrow_days": 10, "fine_per_day": "10.00"},
            follow_redirects=True,
        )
        self.assertEqual(rule_resp.status_code, 200)
        self.assertIn(b"updated successfully", rule_resp.data)

        rules = LibraryRule.get_active_rules()
        self.assertEqual(rules.max_books_per_student, 4)
        self.assertEqual(rules.default_borrow_days, 10)
        self.assertEqual(rules.fine_rate_decimal, Decimal("10.00"))

        # Create a past-due loan (due 4 days ago, currently ISSUED in DB)
        today = date.today()
        tx = BookIssue(
            transaction_code="TXN-OVERDUE-1",
            student_id=self.active_student.id,
            book_id=self.book_extra.id,
            issued_by_user_id=self.admin.id,
            issue_date=today - timedelta(days=14),
            due_date=today - timedelta(days=4),
            return_date=None,
            status=BookIssue.STATUS_ISSUED,
            daily_fine_rate=rules.fine_rate_decimal,
        )
        self.book_extra.available_copies -= 1
        db.session.add(tx)
        db.session.commit()

        # Visiting /circulation/overdue auto-detects OVERDUE, calculates 4 days * 10.00 = 40.00
        ov_resp = self.client.get("/circulation/overdue")
        self.assertEqual(ov_resp.status_code, 200)
        self.assertIn(b"TXN-OVERDUE-1", ov_resp.data)
        self.assertIn(b"4 day(s)", ov_resp.data)
        self.assertIn(b"40.00", ov_resp.data)

        db.session.refresh(tx)
        self.assertEqual(tx.status, BookIssue.STATUS_OVERDUE)
        self.assertEqual(tx.computed_fine(), Decimal("40.00"))

        # Return the overdue book -> status MUST become RETURNED (never stays OVERDUE), fine freezes at 40.00
        self.client.post(
            f"/circulation/{tx.id}/return",
            data={"return_date": today.isoformat()},
            follow_redirects=True,
        )
        db.session.refresh(tx)
        self.assertEqual(tx.status, BookIssue.STATUS_RETURNED)
        self.assertEqual(tx.effective_status(), BookIssue.STATUS_RETURNED)
        self.assertEqual(tx.fine_amount, Decimal("40.00"))
        self.assertEqual(tx.outstanding_fine(), Decimal("40.00"))

        # Record full fine payment (40.00)
        pay_resp = self.client.post(
            f"/circulation/{tx.id}/pay-fine",
            data={"amount_paid": "40.00", "payment_method": "Card", "notes": "Desk swipe"},
            follow_redirects=True,
        )
        self.assertEqual(pay_resp.status_code, 200)
        self.assertIn(b"Fine payment of 40.00 recorded", pay_resp.data)
        self.assertEqual(FinePayment.query.filter_by(book_issue_id=tx.id).count(), 1)
        self.assertEqual(tx.outstanding_fine(), Decimal("0.00"))

        # Duplicate payment strictly prevented
        dup_pay = self.client.post(
            f"/circulation/{tx.id}/pay-fine",
            data={"amount_paid": "40.00", "payment_method": "Cash"},
            follow_redirects=True,
        )
        self.assertIn(b"No outstanding fine balance remains", dup_pay.data)
        self.assertEqual(FinePayment.query.filter_by(book_issue_id=tx.id).count(), 1)
        self._logout()

    # 9 & 10. Inactive student blocked & borrowing limit enforced
    def test_03_inactive_student_blocked_and_borrowing_limit_enforced(self):
        self._login("p5admin@inst.edu", "AdminPass123!")

        # Set borrowing limit to 1 book per student
        self.client.post(
            "/admin/settings",
            data={"max_books_per_student": 1, "default_borrow_days": 7, "fine_per_day": "5.00"},
            follow_redirects=True,
        )

        today = date.today()
        due = today + timedelta(days=7)

        # Scenario 9: Inactive student blocked
        inact_resp = self.client.post(
            "/circulation/issue",
            data={
                "student_id": self.inactive_student.id,
                "book_id": self.book_avail.id,
                "issue_date": today.isoformat(),
                "due_date": due.isoformat(),
            },
            follow_redirects=True,
        )
        self.assertIn(b"student account is inactive", inact_resp.data)
        self.assertEqual(BookIssue.query.count(), 0)

        # Scenario 10: Active student borrows 1 book -> succeeds
        self.client.post(
            "/circulation/issue",
            data={
                "student_id": self.active_student.id,
                "book_id": self.book_avail.id,
                "issue_date": today.isoformat(),
                "due_date": due.isoformat(),
            },
            follow_redirects=True,
        )
        self.assertEqual(BookIssue.query.count(), 1)

        # Second active loan exceeds limit of 1 -> blocked
        limit_resp = self.client.post(
            "/circulation/issue",
            data={
                "student_id": self.active_student.id,
                "book_id": self.book_extra.id,
                "issue_date": today.isoformat(),
                "due_date": due.isoformat(),
            },
            follow_redirects=True,
        )
        self.assertIn(b"Borrowing limit reached", limit_resp.data)
        self.assertEqual(BookIssue.query.count(), 1)
        self._logout()

    # 11, 12, 13, 14. Student history, Activity Logs, RBAC permissions, and Dashboard stats
    def test_04_student_history_audit_logs_permissions_and_dashboard_stats(self):
        # Scenario 13: Student blocked (403) from all circulation & settings routes
        self._login("actstu@inst.edu", "StuPass123!")
        for path in (
            "/circulation/",
            "/circulation/issue",
            "/circulation/return",
            "/circulation/overdue",
            "/circulation/fines",
            "/admin/issue-return",
            "/admin/settings",
        ):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 403, f"Student should receive 403 on {path}")
        self._logout()

        # Librarian allowed on circulation routes, blocked (403) on /admin/settings
        self._login("p5lib@inst.edu", "LibPass123!")
        self.assertEqual(self.client.get("/circulation/issue").status_code, 200)
        self.assertEqual(self.client.get("/admin/settings").status_code, 403)

        today = date.today()
        # Issue 2 books: 1 overdue unreturned (5 days past due -> fine 25.00), 1 returned today
        self.client.post(
            "/circulation/issue",
            data={
                "student_id": self.active_student.id,
                "book_id": self.book_avail.id,
                "issue_date": (today - timedelta(days=10)).isoformat(),
                "due_date": (today - timedelta(days=5)).isoformat(),
            },
            follow_redirects=True,
        )
        self.client.post(
            "/circulation/issue",
            data={
                "student_id": self.active_student.id,
                "book_id": self.book_extra.id,
                "issue_date": today.isoformat(),
                "due_date": (today + timedelta(days=14)).isoformat(),
            },
            follow_redirects=True,
        )
        tx2 = BookIssue.query.filter_by(book_id=self.book_extra.id).first()
        self.client.post(f"/circulation/{tx2.id}/return", data={"return_date": today.isoformat()}, follow_redirects=True)
        self._logout()

        # Scenario 11 & 14: Admin checks Student Borrowing History & Admin Dashboard stats
        self._login("p5admin@inst.edu", "AdminPass123!")

        stu_profile = self.client.get(f"/admin/students/{self.active_student.id}")
        self.assertEqual(stu_profile.status_code, 200)
        stu_html = stu_profile.data.decode("utf-8")
        self.assertIn("Clean Code", stu_html)
        self.assertIn("Design Patterns", stu_html)
        self.assertIn("25.00", stu_html)  # outstanding overdue fine
        self.assertIn("Current Loans: 1", stu_html)
        self.assertIn("Returned History: 1", stu_html)

        dash = self.client.get("/admin/dashboard")
        self.assertEqual(dash.status_code, 200)
        dash_html = dash.data.decode("utf-8")
        self.assertIn("Total Issued: 2", dash_html)
        self.assertIn("Returns: 1", dash_html)
        self.assertIn("Recent Borrowing Activity", dash_html)
        self.assertIn("Clean Code", dash_html)

        # Borrowing records filtering & pagination check
        rec_overdue = self.client.get("/admin/issue-return?status=OVERDUE")
        tbody_html = rec_overdue.data.decode("utf-8").split("<tbody>", 1)[1].split("</tbody>", 1)[0]
        self.assertIn("Clean Code", tbody_html)
        self.assertNotIn("Design Patterns", tbody_html)

        # Scenario 12: Verify Activity Logs captured circulation actions
        tx1 = BookIssue.query.filter_by(book_id=self.book_avail.id).first()
        self.client.post(
            f"/circulation/{tx1.id}/pay-fine",
            data={"amount_paid": "15.00", "payment_method": "Cash"},
            follow_redirects=True,
        )
        self.client.post(
            "/admin/settings",
            data={"max_books_per_student": 6, "default_borrow_days": 14, "fine_per_day": "5.00"},
            follow_redirects=True,
        )

        actions = {
            log.action
            for log in ActivityLog.query.filter(
                ActivityLog.action.in_([
                    ActivityLog.ACTION_BOOK_ISSUED,
                    ActivityLog.ACTION_BOOK_RETURNED,
                    ActivityLog.ACTION_BOOK_MARKED_OVERDUE,
                    ActivityLog.ACTION_FINE_PAYMENT_RECORDED,
                    ActivityLog.ACTION_BORROWING_RULE_UPDATED,
                ])
            ).all()
        }
        self.assertEqual(
            actions,
            {
                ActivityLog.ACTION_BOOK_ISSUED,
                ActivityLog.ACTION_BOOK_RETURNED,
                ActivityLog.ACTION_BOOK_MARKED_OVERDUE,
                ActivityLog.ACTION_FINE_PAYMENT_RECORDED,
                ActivityLog.ACTION_BORROWING_RULE_UPDATED,
            },
        )
        self._logout()


if __name__ == "__main__":
    unittest.main()
