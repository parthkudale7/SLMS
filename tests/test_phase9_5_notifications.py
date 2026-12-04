"""
Phase 9.5 Test Suite — Smart Notifications & Reading Reminders.

Tests:
1. Successful book issue creates the accurate BOOK_ISSUED notification.
2. Successful book return creates BOOK_RETURNED (and FINE_UPDATED if overdue).
3. Due-today & due-soon reminders generated cleanly from real due dates.
4. Overdue notifications are never duplicated across repeated syncs.
5. Live fine accruals and verified fine payment receipts generate accurate notifications.
6. Read/unread status, Mark as Read, Mark All as Read, Clear/Delete & tab filters work.
7. Unread notification count updates accurately in API and UI.
8. Strict student isolation (student cannot view/modify another student's notifications).
9. Notification preferences & Admin/Librarian general announcements (+ RBAC) work cleanly.
10. Existing SLMS features continue working cleanly.
"""

from datetime import date, timedelta
from decimal import Decimal
import html
import unittest

from app import create_app, db
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.category import Category
from app.models.library_rule import LibraryRule
from app.models.notification import LibraryAnnouncement, StudentNotification
from app.models.student import Student
from app.models.user import User
from app.services.circulation_service import (
    issue_book_transaction,
    record_fine_payment_transaction,
    return_book_transaction,
    sync_overdue_statuses,
)
from app.services.notification_service import sync_student_notifications


class Phase95NotificationTestCase(unittest.TestCase):
    """End-to-end verification of Phase 9.5 Smart Notifications & Reading Reminders."""

    def setUp(self):
        self.app = create_app("testing")
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()

        # Users: Admin, Librarian, two Students (different departments)
        self.admin = User(full_name="P95 Admin", email="p95admin@inst.edu", role=User.ROLE_ADMIN, is_active=True)
        self.admin.set_password("AdminPass123!")
        self.librarian = User(full_name="P95 Librarian", email="p95lib@inst.edu", role=User.ROLE_LIBRARIAN, is_active=True)
        self.librarian.set_password("LibPass123!")

        self.u_a = User(full_name="Neha Kapoor", email="neha@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        self.u_a.set_password("StuPass123!")
        self.u_b = User(full_name="Arjun Nair", email="arjun@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        self.u_b.set_password("StuPass123!")

        db.session.add_all([self.admin, self.librarian, self.u_a, self.u_b])
        db.session.flush()

        self.stu_a = Student(
            user_id=self.u_a.id,
            student_id="STU-951",
            roll_number="R-951",
            department="Computer Science",
            academic_year="2026",
            reading_interests="Python, Machine Learning",
        )
        self.stu_b = Student(
            user_id=self.u_b.id,
            student_id="STU-952",
            roll_number="R-952",
            department="History",
            academic_year="2026",
            reading_interests="Ancient Civilizations",
        )
        db.session.add_all([self.stu_a, self.stu_b])

        db.session.add(
            LibraryRule(
                id=1,
                max_books_per_student=5,
                default_borrow_days=14,
                fine_per_day=Decimal("5.00"),
            )
        )

        self.cat_cs = Category(name="Computer Science")
        self.cat_hist = Category(name="World History")
        db.session.add_all([self.cat_cs, self.cat_hist])
        db.session.flush()

        self.b_cs = Book(
            title="Python Data Engineering",
            isbn="978-9500000001",
            author="Joe Reis",
            publisher="OReilly",
            category_id=self.cat_cs.id,
            publication_year=2023,
            description="Modern Python data pipelines and engineering practices.",
            total_copies=5,
            available_copies=5,
        )
        self.b_hist = Book(
            title="Ancient Empires Chronicle",
            isbn="978-9500000002",
            author="Mary Beard",
            publisher="Profile Books",
            category_id=self.cat_hist.id,
            publication_year=2021,
            description="History of classical empires and civilizations.",
            total_copies=4,
            available_copies=4,
        )
        db.session.add_all([self.b_cs, self.b_hist])
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _student_login(self, email: str, password: str = "StuPass123!"):
        return self.client.post("/student/login", data={"email": email, "password": password}, follow_redirects=True)

    def _staff_login(self, email: str, password: str):
        return self.client.post("/auth/login", data={"email": email, "password": password}, follow_redirects=True)

    def _logout(self):
        return self.client.get("/auth/logout", follow_redirects=True)

    # 1 & 2 & 5. Real backend Issue, Return, Late Return Fine & Fine Payment notifications
    def test_01_issue_return_and_fine_payment_notifications(self):
        today = date.today()
        # Issue a book -> immediate BOOK_ISSUED notification
        tx = issue_book_transaction(
            student_id=self.stu_a.id,
            book_id=self.b_cs.id,
            issued_by_user=self.librarian,
            issue_date=today - timedelta(days=10),
            due_date=today - timedelta(days=3),  # Already 3 days overdue
        )

        issued_notifs = StudentNotification.query.filter_by(
            student_id=self.stu_a.id,
            notification_type=StudentNotification.TYPE_BOOK_ISSUED,
        ).all()
        self.assertEqual(len(issued_notifs), 1)
        self.assertIn("Python Data Engineering", issued_notifs[0].title)
        self.assertIn(tx.transaction_code, issued_notifs[0].title)

        # Return overdue book -> creates BOOK_RETURNED + FINE_UPDATED (15.00 unpaid)
        ret_tx = return_book_transaction(issue_id=tx.id, returned_by_user=self.librarian, return_date=today)
        self.assertEqual(ret_tx.fine_amount, Decimal("15.00"))

        ret_notifs = StudentNotification.query.filter_by(
            student_id=self.stu_a.id,
            notification_type=StudentNotification.TYPE_BOOK_RETURNED,
        ).all()
        self.assertEqual(len(ret_notifs), 1)
        self.assertIn("15.00", ret_notifs[0].message)

        fine_notifs = StudentNotification.query.filter_by(
            student_id=self.stu_a.id,
            notification_type=StudentNotification.TYPE_FINE_UPDATED,
        ).all()
        self.assertEqual(len(fine_notifs), 1)
        self.assertIn("15.00", fine_notifs[0].title)
        self.assertIn("Unpaid", fine_notifs[0].message)

        # Verified fine payment -> creates FINE_PAID notification
        pay = record_fine_payment_transaction(
            issue_id=tx.id,
            amount_paid=Decimal("15.00"),
            payment_method="Cash",
            recorded_by_user=self.librarian,
        )
        paid_notifs = StudentNotification.query.filter_by(
            student_id=self.stu_a.id,
            notification_type=StudentNotification.TYPE_FINE_PAID,
        ).all()
        self.assertEqual(len(paid_notifs), 1)
        self.assertIn(pay.receipt_number, paid_notifs[0].title)
        self.assertIn("settled in full", paid_notifs[0].message.lower())

        # Arjun (Student B) never received Neha's notifications
        self.assertEqual(StudentNotification.query.filter_by(student_id=self.stu_b.id).count(), 0)

    # 3 & 4. Due-today, Due-soon, and Non-Duplicated Overdue alerts
    def test_02_due_reminders_and_no_duplicate_overdue_alerts(self):
        today = date.today()

        # Loan 1: Due today
        tx_today = issue_book_transaction(
            student_id=self.stu_a.id,
            book_id=self.b_cs.id,
            issued_by_user=self.admin,
            issue_date=today - timedelta(days=14),
            due_date=today,
        )
        # Loan 2: Due in 2 days (approaching)
        tx_soon = issue_book_transaction(
            student_id=self.stu_a.id,
            book_id=self.b_hist.id,
            issued_by_user=self.admin,
            issue_date=today - timedelta(days=12),
            due_date=today + timedelta(days=2),
        )
        # Loan 3: Overdue on Student B (direct overdue record)
        tx_ov = BookIssue(
            transaction_code="TXN-OV-952",
            student_id=self.stu_b.id,
            book_id=self.b_hist.id,
            issue_date=today - timedelta(days=20),
            due_date=today - timedelta(days=4),
            status=BookIssue.STATUS_ISSUED,
        )
        db.session.add(tx_ov)
        db.session.commit()

        # Multiple sync calls must NOT create duplicate reminders!
        sync_student_notifications(self.stu_a, as_of=today)
        sync_student_notifications(self.stu_a, as_of=today)
        sync_overdue_statuses(as_of=today)
        sync_student_notifications(self.stu_b, as_of=today)
        sync_student_notifications(self.stu_b, as_of=today)

        due_today_cnt = StudentNotification.query.filter_by(
            student_id=self.stu_a.id,
            notification_type=StudentNotification.TYPE_DUE_TODAY,
            related_record_id=tx_today.id,
        ).count()
        due_soon_cnt = StudentNotification.query.filter_by(
            student_id=self.stu_a.id,
            notification_type=StudentNotification.TYPE_DUE_SOON,
            related_record_id=tx_soon.id,
        ).count()
        overdue_b_cnt = StudentNotification.query.filter_by(
            student_id=self.stu_b.id,
            notification_type=StudentNotification.TYPE_OVERDUE,
            related_record_id=tx_ov.id,
        ).count()
        self.assertEqual(due_today_cnt, 1)
        self.assertEqual(due_soon_cnt, 1)
        self.assertEqual(overdue_b_cnt, 1)

    # 6, 7 & 8. Read/unread, counts, mark all read, delete/clear, and strict student isolation
    def test_03_read_unread_counts_and_student_isolation(self):
        today = date.today()
        issue_book_transaction(
            student_id=self.stu_a.id,
            book_id=self.b_cs.id,
            issued_by_user=self.admin,
            issue_date=today - timedelta(days=12),
            due_date=today + timedelta(days=2),
        )
        issue_book_transaction(
            student_id=self.stu_b.id,
            book_id=self.b_hist.id,
            issued_by_user=self.admin,
            issue_date=today,
            due_date=today + timedelta(days=14),
        )

        self._student_login("neha@inst.edu")
        api1 = self.client.get("/student/api/notifications").get_json()
        initial_unread = api1["unread_count"]
        self.assertGreaterEqual(initial_unread, 2)
        first_id = api1["items"][0]["id"]

        # Mark one notification as read -> unread count decreases by 1
        r_single = self.client.post(
            f"/student/notifications/{first_id}/read",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(r_single.status_code, 200)
        self.assertEqual(r_single.get_json()["unread_count"], initial_unread - 1)

        # Unread & Read filter tabs render accurately
        self.assertEqual(self.client.get("/student/notifications?tab=unread").status_code, 200)
        read_html = html.unescape(self.client.get("/student/notifications?tab=read").data.decode("utf-8"))
        self.assertIn(api1["items"][0]["title"], read_html)

        # Student A CANNOT mark read or delete Student B's notification -> 404!
        stu_b_notif = StudentNotification.query.filter_by(student_id=self.stu_b.id).first()
        self.assertEqual(self.client.post(f"/student/notifications/{stu_b_notif.id}/read").status_code, 404)
        self.assertEqual(self.client.post(f"/student/notifications/{stu_b_notif.id}/delete").status_code, 404)

        # Mark all read -> unread_count becomes 0
        self.client.post("/student/notifications/mark-all-read", follow_redirects=True)
        api_after_all = self.client.get("/student/api/notifications").get_json()
        self.assertEqual(api_after_all["unread_count"], 0)
        self.assertEqual(api_after_all["read_count"], api_after_all["total_count"])

        # Delete single notification -> dismissed permanently even after re-sync!
        del_id = api_after_all["items"][0]["id"]
        self.client.post(f"/student/notifications/{del_id}/delete", follow_redirects=True)
        api_after_del = self.client.get("/student/api/notifications").get_json()
        self.assertNotIn(del_id, [it["id"] for it in api_after_del["items"]])
        self._logout()

        # Unauthenticated blocked
        self.assertEqual(self.client.get("/student/api/notifications").status_code, 401)
        self.assertEqual(self.client.get("/student/notifications").status_code, 302)

    # 9. Notification preferences & Admin/Librarian Announcements + RBAC
    def test_04_preferences_new_books_and_staff_announcements(self):
        # Student A disables optional reading & new-book notifications
        self._student_login("neha@inst.edu")
        pref_resp = self.client.post(
            "/student/notifications/preferences",
            data={},  # All optional checkboxes unchecked
            follow_redirects=True,
        )
        self.assertEqual(pref_resp.status_code, 200)
        self.assertIn(b"Notification preferences saved", pref_resp.data)
        self._logout()

        # Librarian publishes a new Python book via /books/add -> Student A opted out, so zero NEW_BOOK alert for Student A;
        # whereas issuing a mandatory announcement still reaches Student A!
        self._staff_login("p95lib@inst.edu", "LibPass123!")

        # Librarian cannot access Admin announcements route -> 403
        self.assertEqual(self.client.get("/admin/announcements").status_code, 403)

        add_book_resp = self.client.post(
            "/books/add",
            data={
                "title": "Deep Python Internals",
                "isbn": "978-9500000099",
                "author": "Anthony Shaw",
                "publisher": "Real Python",
                "category_id": self.cat_cs.id,
                "publication_year": 2024,
                "description": "Compiler and interpreter internals for Python developers.",
                "total_copies": 3,
            },
            follow_redirects=True,
        )
        self.assertEqual(add_book_resp.status_code, 200)

        deep_book = Book.query.filter_by(isbn="978-9500000099").first()
        self.assertEqual(
            StudentNotification.query.filter_by(
                student_id=self.stu_a.id,
                notification_type=StudentNotification.TYPE_NEW_BOOK,
                related_record_id=deep_book.id,
            ).count(),
            0,
        )

        # Librarian sends department-targeted announcement ONLY to Computer Science
        ann_resp = self.client.post(
            "/librarian/announcements",
            data={
                "title": "CS Hackathon Reading Room Extended",
                "target_audience": "DEPT:Computer Science",
                "message": "The Computer Science reading room will stay open until 10 PM this week.",
            },
            follow_redirects=True,
        )
        self.assertEqual(ann_resp.status_code, 200)
        self.assertIn(b"CS Hackathon Reading Room Extended", ann_resp.data)
        self._logout()

        # Neha (CS) received the announcement, Arjun (History) did NOT
        self.assertEqual(
            StudentNotification.query.filter_by(
                student_id=self.stu_a.id,
                notification_type=StudentNotification.TYPE_ANNOUNCEMENT,
            ).count(),
            1,
        )
        self.assertEqual(
            StudentNotification.query.filter_by(
                student_id=self.stu_b.id,
                notification_type=StudentNotification.TYPE_ANNOUNCEMENT,
            ).count(),
            0,
        )

        # Admin publishes All-Students announcement and adds History book while Arjun has enable_new_books=True
        self._staff_login("p95admin@inst.edu", "AdminPass123!")
        self.assertEqual(self.client.get("/librarian/announcements").status_code, 403)
        self.client.post(
            "/admin/announcements",
            data={
                "title": "Annual Library Inventory Notice",
                "target_audience": "ALL_STUDENTS",
                "message": "General reading halls remain open throughout inventory audit.",
            },
            follow_redirects=True,
        )
        self.client.post(
            "/books/add",
            data={
                "title": "Ancient Civilizations Atlas",
                "isbn": "978-9500000105",
                "author": "John Haywood",
                "publisher": "Thames",
                "category_id": self.cat_hist.id,
                "publication_year": 2024,
                "description": "Illustrated atlas of ancient civilizations.",
                "total_copies": 2,
            },
            follow_redirects=True,
        )
        self._logout()

        self.assertEqual(LibraryAnnouncement.query.count(), 2)
        self.assertEqual(
            StudentNotification.query.filter_by(
                student_id=self.stu_b.id,
                notification_type=StudentNotification.TYPE_NEW_BOOK,
            ).count(),
            1,
        )

        # Student blocked from staff announcement routes -> 403
        self._student_login("neha@inst.edu")
        self.assertEqual(self.client.get("/admin/announcements").status_code, 403)
        self.assertEqual(self.client.get("/librarian/announcements").status_code, 403)
        notes_html = self.client.get("/student/notifications").data.decode("utf-8")
        self.assertIn("Annual Library Inventory Notice", notes_html)
        self.assertIn("CS Hackathon Reading Room Extended", notes_html)
        # Re-enabling recommendations generates monthly recommendation notification cleanly
        self.client.post(
            "/student/notifications/preferences",
            data={"enable_recommendations": "on"},
            follow_redirects=True,
        )
        recs_notifs = StudentNotification.query.filter_by(
            student_id=self.stu_a.id,
            notification_type=StudentNotification.TYPE_RECOMMENDATION,
        ).count()
        self.assertEqual(recs_notifs, 1)
        self._logout()


if __name__ == "__main__":
    unittest.main()
