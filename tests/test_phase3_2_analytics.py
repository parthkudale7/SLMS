"""
Phase 3.2 Test Suite — Live Dashboard Backend Analytics, Aggregations,
Empty States, Security, and Regression Verification.
"""

from datetime import date, timedelta
import unittest

from sqlalchemy import text

from app import create_app, db
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.category import Category
from app.models.student import Student
from app.models.user import User


class Phase32EmptyAndCurrentSchemaTestCase(unittest.TestCase):
    """Tests against the actual Phase 2/3 schema (users & students only)."""

    API_ENDPOINTS = [
        "/admin/api/dashboard",
        "/admin/api/stats",
        "/admin/api/analytics/issuing-trends",
        "/admin/api/analytics/category-distribution",
        "/admin/api/analytics/usage-overview",
        "/admin/api/recent-activity",
    ]

    def setUp(self):
        self.app = create_app("testing")
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()

        # Provision Admin, Librarian, Active Student, Inactive Student
        admin = User(full_name="Analytics Admin", email="a_admin@inst.edu", role=User.ROLE_ADMIN, is_active=True)
        admin.set_password("AdminPass123!")
        db.session.add(admin)

        lib = User(full_name="Analytics Librarian", email="a_lib@inst.edu", role=User.ROLE_LIBRARIAN, is_active=True)
        lib.set_password("LibPass123!")
        db.session.add(lib)

        s_active = User(full_name="Active Stu", email="s1@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        s_active.set_password("StuPass123!")
        db.session.add(s_active)
        db.session.flush()
        db.session.add(Student(user_id=s_active.id, roll_number="A-01", department="Computer Science", academic_year="2026"))

        s_inactive = User(full_name="Inactive Stu", email="s2@inst.edu", role=User.ROLE_STUDENT, is_active=False)
        s_inactive.set_password("StuPass123!")
        db.session.add(s_inactive)
        db.session.flush()
        db.session.add(Student(user_id=s_inactive.id, roll_number="A-02", department="Physics", academic_year="2026"))

        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _login(self, email, password):
        return self.client.post("/auth/login", data={"email": email, "password": password}, follow_redirects=True)

    # 1. Total student count (total, active, inactive) matches DB
    def test_01_student_counts_match_db(self):
        self._login("a_admin@inst.edu", "AdminPass123!")
        resp = self.client.get("/admin/api/stats")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()

        stu_card = data["cards"]["total_students"]
        self.assertTrue(stu_card["available"])
        self.assertEqual(stu_card["total"], 2)
        self.assertEqual(stu_card["active"], 1)
        self.assertEqual(stu_card["inactive"], 1)

        # Books, Categories & BookIssues tables now exist cleanly with 0 rows
        self.assertTrue(data["cards"]["total_books"]["available"])
        self.assertEqual(data["cards"]["total_books"]["titles_count"], 0)
        self.assertEqual(data["cards"]["total_books"]["copies_count"], 0)
        self.assertTrue(data["cards"]["books_issued"]["available"])
        self.assertEqual(data["cards"]["books_issued"]["active_transactions"], 0)
        self.assertTrue(data["cards"]["overdue_books"]["available"])
        self.assertEqual(data["cards"]["overdue_books"]["count"], 0)
        self.assertEqual(data["missing_modules"], [])

    # 8. Empty database states work (0 students, 0 issues, 0 categories)
    def test_02_empty_database_state_works(self):
        Student.query.delete()
        User.query.filter(User.role != User.ROLE_ADMIN).delete()
        db.session.commit()

        self._login("a_admin@inst.edu", "AdminPass123!")
        resp = self.client.get("/admin/api/dashboard")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()

        self.assertEqual(data["overview"]["cards"]["total_students"]["total"], 0)
        self.assertEqual(data["overview"]["cards"]["total_students"]["active"], 0)
        self.assertTrue(data["issuing_trends"]["available"])
        self.assertEqual(data["issuing_trends"]["total_in_range"], 0)
        self.assertTrue(data["category_distribution"]["available"])
        self.assertEqual(data["category_distribution"]["total_books"], 0)
        self.assertEqual(data["category_distribution"]["labels"], [])
        self.assertTrue(data["usage_overview"]["circulation"]["available"])
        self.assertEqual(data["usage_overview"]["departments"], [])
        self.assertEqual(len(data["recent_activity"]), 1)

    # 9. Unauthorized users cannot access analytics endpoints + no sensitive data leaks
    def test_03_unauthorized_access_and_security(self):
        # Unauthenticated -> 401 JSON
        for ep in self.API_ENDPOINTS:
            r = self.client.get(ep)
            self.assertEqual(r.status_code, 401, f"Endpoint {ep} did not return 401 unauthenticated")

        # Student -> 403 JSON
        self._login("s1@inst.edu", "StuPass123!")
        for ep in self.API_ENDPOINTS:
            r = self.client.get(ep)
            self.assertEqual(r.status_code, 403, f"Student accessed {ep}")
        self.client.get("/auth/logout")

        # Librarian -> 403 JSON
        self._login("a_lib@inst.edu", "LibPass123!")
        for ep in self.API_ENDPOINTS:
            r = self.client.get(ep)
            self.assertEqual(r.status_code, 403, f"Librarian accessed {ep}")
        self.client.get("/auth/logout")

        # Admin -> check input validation & no password_hash leak
        self._login("a_admin@inst.edu", "AdminPass123!")
        bad_months = self.client.get("/admin/api/analytics/issuing-trends?months=99")
        self.assertEqual(bad_months.status_code, 400)

        bad_limit = self.client.get("/admin/api/recent-activity?limit=abc")
        self.assertEqual(bad_limit.status_code, 400)

        payload_raw = self.client.get("/admin/api/dashboard").data.decode("utf-8")
        self.assertNotIn("password_hash", payload_raw)
        self.assertNotIn("scrypt:", payload_raw)


class Phase32WithInventoryAndIssuesTestCase(unittest.TestCase):
    """
    Tests SQL aggregations for books, categories, active issues, overdue calculation,
    returned-book exclusions, and monthly/category charts in an isolated test DB.
    """

    def setUp(self):
        self.app = create_app("testing")
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()

        admin = User(full_name="Inv Admin", email="inv_admin@inst.edu", role=User.ROLE_ADMIN, is_active=True)
        admin.set_password("AdminPass123!")
        db.session.add(admin)

        stu = User(full_name="Inv Student", email="inv_stu@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        stu.set_password("StuPass123!")
        db.session.add(stu)
        db.session.flush()
        db.session.add(Student(user_id=stu.id, roll_number="INV-1", department="CS", academic_year="2026"))
        db.session.commit()

        # Populate real categories & books tables plus temporary book_issues table
        cat_cs = Category(id=1, name="Computer Science")
        cat_math = Category(id=2, name="Mathematics")
        db.session.add_all([cat_cs, cat_math])
        db.session.flush()

        db.session.add_all([
            Book(
                id=1,
                title="Clean Code",
                isbn="978-0132350884",
                author="Robert C. Martin",
                publisher="Prentice Hall",
                category_id=1,
                publication_year=2008,
                total_copies=4,
                available_copies=3,
            ),
            Book(
                id=2,
                title="Algorithms",
                isbn="978-0262033848",
                author="Thomas H. Cormen",
                publisher="MIT Press",
                category_id=1,
                publication_year=2009,
                total_copies=3,
                available_copies=2,
            ),
            Book(
                id=3,
                title="Linear Algebra",
                isbn="978-0980232776",
                author="Gilbert Strang",
                publisher="Wellesley-Cambridge",
                category_id=2,
                publication_year=2016,
                total_copies=3,
                available_copies=2,
            ),
        ])
        db.session.commit()

        today = date.today()
        last_month = (today.replace(day=1) - timedelta(days=1))

        # Populate real BookIssue transactions:
        # 1: Active, NOT overdue (issued today, due in +7 days)
        # 2: Active, OVERDUE (issued last month, due 5 days ago, return_date IS NULL)
        # 3: Active, OVERDUE (issued last month, due 2 days ago, return_date IS NULL)
        # 4: RETURNED past due date (issued last month, due 10 days ago, return_date = yesterday, status = 'RETURNED') -> MUST BE EXCLUDED from active & overdue!
        # 5: RETURNED with status='RETURNED' even if return_date NULL -> MUST BE EXCLUDED from active & overdue!
        db.session.add_all([
            BookIssue(
                id=1,
                transaction_code="TXN-P32-001",
                book_id=1,
                student_id=1,
                issue_date=today,
                due_date=today + timedelta(days=7),
                return_date=None,
                status="ISSUED",
            ),
            BookIssue(
                id=2,
                transaction_code="TXN-P32-002",
                book_id=2,
                student_id=1,
                issue_date=last_month,
                due_date=today - timedelta(days=5),
                return_date=None,
                status="ISSUED",
            ),
            BookIssue(
                id=3,
                transaction_code="TXN-P32-003",
                book_id=3,
                student_id=1,
                issue_date=last_month,
                due_date=today - timedelta(days=2),
                return_date=None,
                status="ISSUED",
            ),
            BookIssue(
                id=4,
                transaction_code="TXN-P32-004",
                book_id=1,
                student_id=1,
                issue_date=last_month,
                due_date=today - timedelta(days=10),
                return_date=today - timedelta(days=1),
                status="RETURNED",
            ),
            BookIssue(
                id=5,
                transaction_code="TXN-P32-005",
                book_id=2,
                student_id=1,
                issue_date=today,
                due_date=today - timedelta(days=5),
                return_date=None,
                status="RETURNED",
            ),
        ])
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def test_04_books_issues_overdue_and_charts_aggregations(self):
        self.client.post("/auth/login", data={"email": "inv_admin@inst.edu", "password": "AdminPass123!"})

        resp = self.client.get("/admin/api/dashboard?months=6")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()

        cards = data["overview"]["cards"]
        # 2. Total books: 3 unique titles, 10 physical copies
        self.assertTrue(cards["total_books"]["available"])
        self.assertEqual(cards["total_books"]["titles_count"], 3)
        self.assertEqual(cards["total_books"]["copies_count"], 10)

        # 3. Active issues: 3 active (excludes rows 4 and 5)
        self.assertTrue(cards["books_issued"]["available"])
        self.assertEqual(cards["books_issued"]["active_transactions"], 3)

        # 4 & 5. Overdue count: 2 overdue (rows 2 and 3; returned rows 4 & 5 excluded!)
        self.assertTrue(cards["overdue_books"]["available"])
        self.assertEqual(cards["overdue_books"]["count"], 2)

        # 6. Monthly issuing trends: 6 labels, sum == 5 transactions across last 2 months, 0 for earlier months
        trends = data["issuing_trends"]
        self.assertTrue(trends["available"])
        self.assertEqual(len(trends["labels"]), 6)
        self.assertEqual(len(trends["counts"]), 6)
        self.assertEqual(trends["total_in_range"], 5)
        self.assertEqual(trends["counts"][-1], 2)  # current month (rows 1 & 5)
        self.assertEqual(trends["counts"][-2], 3)  # last month (rows 2, 3, 4)
        self.assertEqual(trends["counts"][0], 0)   # zero-filled earlier month

        # Check 12-month filter
        trends_12 = self.client.get("/admin/api/analytics/issuing-trends?months=12").get_json()
        self.assertEqual(len(trends_12["labels"]), 12)

        # 7. Category chart: Computer Science (2, 66.7%), Mathematics (1, 33.3%)
        cats = data["category_distribution"]
        self.assertTrue(cats["available"])
        self.assertEqual(cats["labels"], ["Computer Science", "Mathematics"])
        self.assertEqual(cats["counts"], [2, 1])
        self.assertEqual(cats["percentages"], [66.7, 33.3])

        # Usage overview circulation breakdown
        circ = data["usage_overview"]["circulation"]
        self.assertTrue(circ["available"])
        self.assertEqual(circ["total_transactions"], 5)
        self.assertEqual(circ["active_transactions"], 3)
        self.assertEqual(circ["returned_transactions"], 2)
        self.assertEqual(circ["overdue_transactions"], 2)

        # Recent activity includes book/circulation events
        actions = [a["action"] for a in data["recent_activity"]]
        self.assertTrue(any(a in actions for a in ("Book Issued", "Book Returned", "Book Added")))

    def test_05_dashboard_persists_after_app_restart(self):
        # Simulate Flask restart with a fresh create_app("testing")
        self.ctx.pop()
        new_app = create_app("testing")
        with new_app.app_context():
            client = new_app.test_client()
            client.post("/auth/login", data={"email": "inv_admin@inst.edu", "password": "AdminPass123!"})
            resp = client.get("/admin/api/stats")
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.get_json()["cards"]["total_students"]["total"], 1)
        # Re-push original context for tearDown cleanup
        self.ctx = self.app.app_context()
        self.ctx.push()


if __name__ == "__main__":
    unittest.main()
