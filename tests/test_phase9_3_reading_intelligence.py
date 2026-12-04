"""
Phase 9.3 Test Suite — Personalized Reading Intelligence.

Tests:
1. Reading statistics match database records.
2. Different students see different personalized insights with strict data isolation.
3. Recommendations use actual borrowing history, related categories, popularity, and avoid repeats/unavailable.
4. New students receive popularity-based fallback recommendations and honest zero insights.
5. Monthly reading goals can be created, persisted, updated, and validated.
6. Goal progress strictly counts returned/completed books in the current month (never active issued loans).
7. Interactive Chart.js datasets and timeline events reflect real student records.
8. Role-based access control & student data isolation across endpoints.
9. Existing Phase 9.1 recommendation & Phase 9.2 smart search endpoints continue working.
"""

from datetime import date, timedelta
import json
import re
import unittest

from app import create_app, db
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.category import Category
from app.models.reading_goal import ReadingGoal
from app.models.student import Student
from app.models.user import User
from app.services.recommendation_service import get_recommendations_for_student


def _shift_month(ref: date, delta_months: int) -> date:
    """Shift a calendar date safely backward/forward by whole months."""
    total = ref.year * 12 + (ref.month - 1) + delta_months
    yr = total // 12
    mo = (total % 12) + 1
    return date(yr, mo, min(ref.day, 28))


class Phase93ReadingIntelligenceTestCase(unittest.TestCase):
    """End-to-end verification of Phase 9.3 Personalized Reading Intelligence."""

    def setUp(self):
        self.app = create_app("testing")
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()

        # Staff users for RBAC tests
        self.admin = User(full_name="P93 Admin", email="p93admin@inst.edu", role=User.ROLE_ADMIN, is_active=True)
        self.admin.set_password("AdminPass123!")
        self.librarian = User(full_name="P93 Librarian", email="p93lib@inst.edu", role=User.ROLE_LIBRARIAN, is_active=True)
        self.librarian.set_password("LibPass123!")

        # Three students: CS reader, Literature reader, and Brand-New reader
        self.u_cs = User(full_name="Rohan Verma", email="rohan@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        self.u_lit = User(full_name="Meera Iyer", email="meera@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        self.u_new = User(full_name="Kabir Shah", email="kabir@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        for u in (self.u_cs, self.u_lit, self.u_new):
            u.set_password("StuPass123!")

        db.session.add_all([self.admin, self.librarian, self.u_cs, self.u_lit, self.u_new])
        db.session.flush()

        self.stu_cs = Student(
            user_id=self.u_cs.id,
            student_id="STU-931",
            roll_number="R-931",
            department="Computer Science",
            academic_year="2026",
            reading_interests="Python, Machine Learning",
        )
        self.stu_lit = Student(
            user_id=self.u_lit.id,
            student_id="STU-932",
            roll_number="R-932",
            department="Literature",
            academic_year="2026",
            reading_interests="Fiction, World History",
        )
        self.stu_new = Student(
            user_id=self.u_new.id,
            student_id="STU-933",
            roll_number="R-933",
            department="Computer Science",
            academic_year="2026",
        )
        db.session.add_all([self.stu_cs, self.stu_lit, self.stu_new])

        self.cat_cs = Category(name="Computer Science")
        self.cat_ai = Category(name="Artificial Intelligence")
        self.cat_lit = Category(name="Classic Literature")
        db.session.add_all([self.cat_cs, self.cat_ai, self.cat_lit])
        db.session.flush()

        self.b_cs_1 = Book(
            title="Python Systems Design",
            isbn="978-9300000001",
            author="Martin Kleppmann",
            publisher="OReilly",
            category_id=self.cat_cs.id,
            publication_year=2022,
            description="Distributed systems, Python data architecture, and storage engines.",
            total_copies=5,
            available_copies=4,
        )
        self.b_cs_2 = Book(
            title="Algorithms in Practice",
            isbn="978-9300000002",
            author="Martin Kleppmann",
            publisher="MIT Press",
            category_id=self.cat_cs.id,
            publication_year=2021,
            description="Graph algorithms, sorting, and algorithmic data structures.",
            total_copies=4,
            available_copies=3,
        )
        self.b_ai_avail = Book(
            title="Neural Networks with Python",
            isbn="978-9300000003",
            author="Francois Chollet",
            publisher="Manning",
            category_id=self.cat_ai.id,
            publication_year=2023,
            description="Deep learning architecture and Python machine learning foundations.",
            total_copies=4,
            available_copies=4,
        )
        self.b_ai_unavail = Book(
            title="Unavailable AI Lab Guide",
            isbn="978-9300000004",
            author="Ian Goodfellow",
            publisher="MIT Press",
            category_id=self.cat_ai.id,
            publication_year=2020,
            description="Deep neural networks textbook currently checked out.",
            total_copies=2,
            available_copies=0,
        )
        self.b_lit_1 = Book(
            title="Pride and Prejudice",
            isbn="978-9300000005",
            author="Jane Austen",
            publisher="Penguin",
            category_id=self.cat_lit.id,
            publication_year=2019,
            description="Classic English novel of manners and literature.",
            total_copies=4,
            available_copies=3,
        )
        self.b_lit_2 = Book(
            title="Emma Classic Edition",
            isbn="978-9300000006",
            author="Jane Austen",
            publisher="Oxford",
            category_id=self.cat_lit.id,
            publication_year=2020,
            description="Beloved 19th century English classic novel.",
            total_copies=3,
            available_copies=2,
        )
        db.session.add_all([
            self.b_cs_1,
            self.b_cs_2,
            self.b_ai_avail,
            self.b_ai_unavail,
            self.b_lit_1,
            self.b_lit_2,
        ])
        db.session.flush()

        today = date.today()
        month_start = today.replace(day=1)
        prev_month = _shift_month(today, -1)
        two_months_ago = _shift_month(today, -2)

        # Rohan (CS student) history:
        # - 1 returned this month (b_cs_1)
        # - 1 returned 2 months ago (b_cs_2) -> same author Martin Kleppmann!
        # - 1 currently ISSUED this month (b_cs_1 borrowed again! So repeated borrow >= 2 AND active loan)
        # - 1 currently OVERDUE from last month (b_ai_unavail)
        # Total = 4 borrowed, 2 returned (1 this month), 2 currently borrowed (1 in progress this month)
        db.session.add_all([
            BookIssue(
                transaction_code="TXN-CS-931",
                student_id=self.stu_cs.id,
                book_id=self.b_cs_1.id,
                issue_date=month_start,
                due_date=month_start + timedelta(days=14),
                return_date=today,
                status=BookIssue.STATUS_RETURNED,
            ),
            BookIssue(
                transaction_code="TXN-CS-932",
                student_id=self.stu_cs.id,
                book_id=self.b_cs_2.id,
                issue_date=two_months_ago,
                due_date=two_months_ago + timedelta(days=14),
                return_date=two_months_ago + timedelta(days=5),
                status=BookIssue.STATUS_RETURNED,
            ),
            BookIssue(
                transaction_code="TXN-CS-933",
                student_id=self.stu_cs.id,
                book_id=self.b_cs_1.id,
                issue_date=today,
                due_date=today + timedelta(days=14),
                status=BookIssue.STATUS_ISSUED,
            ),
            BookIssue(
                transaction_code="TXN-CS-934",
                student_id=self.stu_cs.id,
                book_id=self.b_ai_unavail.id,
                issue_date=prev_month,
                due_date=today - timedelta(days=3),
                status=BookIssue.STATUS_OVERDUE,
            ),
        ])

        # Meera (Lit student) history:
        # - 2 returned books by Jane Austen in Classic Literature
        db.session.add_all([
            BookIssue(
                transaction_code="TXN-LIT-931",
                student_id=self.stu_lit.id,
                book_id=self.b_lit_1.id,
                issue_date=prev_month,
                due_date=prev_month + timedelta(days=14),
                return_date=prev_month + timedelta(days=7),
                status=BookIssue.STATUS_RETURNED,
            ),
            BookIssue(
                transaction_code="TXN-LIT-932",
                student_id=self.stu_lit.id,
                book_id=self.b_lit_1.id,
                issue_date=today,
                due_date=today + timedelta(days=14),
                return_date=today,
                status=BookIssue.STATUS_RETURNED,
            ),
        ])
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

    # 1. Reading statistics match database records + dashboard UI renders My Reading Insights
    def test_01_reading_statistics_match_database(self):
        self._student_login("rohan@inst.edu")

        dash_resp = self.client.get("/student/dashboard")
        self.assertEqual(dash_resp.status_code, 200)
        html = dash_resp.data.decode("utf-8")
        self.assertIn("My Reading Insights", html)
        self.assertIn("Monthly Reading Goal", html)
        self.assertIn("Reading Activity Timeline", html)
        self.assertIn("Computer Science", html)
        self.assertIn("Martin Kleppmann", html)

        insights = self.client.get("/student/api/reading-insights").get_json()
        self.assertEqual(insights["status"], "success")
        self.assertTrue(insights["has_history"])
        summary = insights["summary"]
        self.assertEqual(summary["total_borrowed"], 4)
        self.assertEqual(summary["currently_borrowed"], 2)
        self.assertEqual(summary["total_returned"], 2)
        self.assertEqual(summary["overdue_count"], 1)
        self.assertEqual(summary["most_read_category"]["name"], "Computer Science")
        self.assertEqual(summary["most_read_category"]["count"], 3)
        self.assertEqual(summary["favourite_authors"][0]["name"], "Martin Kleppmann")
        self.assertEqual(summary["favourite_authors"][0]["count"], 3)

        # Timeline strictly matches real events (no synthetic entries, no Meera loans)
        tx_codes = {ev["transaction_code"] for ev in insights["timeline"]}
        self.assertEqual(tx_codes, {"TXN-CS-931", "TXN-CS-932", "TXN-CS-933", "TXN-CS-934"})
        self.assertNotIn("TXN-LIT-931", tx_codes)
        self._logout()

    # 2 & 8. Different students see distinct insights and strict data isolation
    def test_02_distinct_insights_and_student_isolation(self):
        self._student_login("meera@inst.edu")
        meera_insights = self.client.get("/student/api/reading-insights").get_json()
        self.assertEqual(meera_insights["summary"]["total_borrowed"], 2)
        self.assertEqual(meera_insights["summary"]["currently_borrowed"], 0)
        self.assertEqual(meera_insights["summary"]["total_returned"], 2)
        self.assertEqual(meera_insights["summary"]["most_read_category"]["name"], "Classic Literature")
        self.assertEqual(meera_insights["summary"]["favourite_authors"][0]["name"], "Jane Austen")

        meera_tx = {ev["transaction_code"] for ev in meera_insights["timeline"]}
        self.assertEqual(meera_tx, {"TXN-LIT-931", "TXN-LIT-932"})
        self.assertNotIn("TXN-CS-931", meera_tx)
        self._logout()

        # RBAC check: unauthenticated -> 401/302; staff -> 403
        self.assertEqual(self.client.get("/student/api/reading-insights").status_code, 401)
        self.assertEqual(
            self.client.post("/student/reading-goal", json={"target_books": 5}).status_code,
            401,
        )

        self._staff_login("p93admin@inst.edu", "AdminPass123!")
        self.assertEqual(self.client.get("/student/api/reading-insights").status_code, 403)
        self.assertEqual(self.client.post("/student/reading-goal", json={"target_books": 5}).status_code, 403)
        self._logout()

        self._staff_login("p93lib@inst.edu", "LibPass123!")
        self.assertEqual(self.client.get("/student/api/reading-insights").status_code, 403)
        self._logout()

    # 3 & 4. Improved recommendation logic + related categories + repeated borrow avoidance + cold-start fallback
    def test_03_recommendations_and_cold_start_fallback(self):
        # Rohan borrowed Computer Science & Artificial Intelligence -> should recommend Neural Networks with Python
        # and must exclude Unavailable AI Lab Guide (0 available) and Python Systems Design (borrowed repeatedly)
        cs_recs = get_recommendations_for_student(self.stu_cs, limit=6)
        self.assertEqual(cs_recs["mode"], "hybrid")
        cs_titles = [r["title"] for r in cs_recs["recommendations"]]
        self.assertIn("Neural Networks with Python", cs_titles)
        self.assertNotIn("Unavailable AI Lab Guide", cs_titles)
        self.assertNotIn("Python Systems Design", cs_titles)
        for r in cs_recs["recommendations"]:
            self.assertTrue(r["is_available"])
            self.assertTrue(bool(r["reason"]))

        # Kabir (new student, 0 borrowing history) receives cold-start popularity/interest fallback
        self._student_login("kabir@inst.edu")
        new_recs = self.client.get("/student/api/recommendations?limit=5").get_json()
        self.assertEqual(new_recs["mode"], "cold_start")
        self.assertFalse(new_recs["has_history"])
        self.assertGreater(len(new_recs["recommendations"]), 0)
        self.assertNotIn("Unavailable AI Lab Guide", [r["title"] for r in new_recs["recommendations"]])

        new_insights = self.client.get("/student/api/reading-insights").get_json()
        self.assertFalse(new_insights["has_history"])
        self.assertEqual(new_insights["summary"]["total_borrowed"], 0)
        self.assertIsNone(new_insights["summary"]["most_read_category"])
        self.assertEqual(new_insights["timeline"], [])
        self._logout()

    # 5 & 6. Monthly reading goals creation, update, validation, and strict completion calculation
    def test_04_monthly_goals_and_strict_completion_calculation(self):
        self._student_login("rohan@inst.edu")

        # Initially unset
        initial = self.client.get("/student/api/reading-insights").get_json()["goal"]
        self.assertFalse(initial["goal_is_set"])
        # Only TXN-CS-931 was returned THIS month (TXN-CS-932 was 2 months ago; TXN-CS-933 is ISSUED not returned!)
        self.assertEqual(initial["completed_this_month"], 1)
        self.assertEqual(initial["in_progress_this_month"], 1)

        # Create monthly goal = 4 books via HTML form POST
        save_resp = self.client.post(
            "/student/reading-goal",
            data={"target_books": "4"},
            follow_redirects=True,
        )
        self.assertEqual(save_resp.status_code, 200)
        self.assertIn(b"Monthly reading goal saved: 4", save_resp.data)

        g1 = self.client.get("/student/api/reading-insights").get_json()["goal"]
        self.assertTrue(g1["goal_is_set"])
        self.assertEqual(g1["target_books"], 4)
        self.assertEqual(g1["completed_this_month"], 1)  # Still 1; issued book NOT counted!
        self.assertEqual(g1["completion_pct"], 25)
        self.assertEqual(g1["remaining_books"], 3)
        self.assertFalse(g1["goal_achieved"])

        # Update monthly goal = 1 book via JSON POST -> marks Monthly Goal Achieved!
        upd_resp = self.client.post(
            "/student/reading-goal",
            json={"target_books": 1},
        )
        self.assertEqual(upd_resp.status_code, 200)
        g2 = upd_resp.get_json()["goal"]
        self.assertEqual(g2["target_books"], 1)
        self.assertEqual(g2["completion_pct"], 100)
        self.assertTrue(g2["goal_achieved"])

        # Persisted in SQLite `reading_goals` table cleanly (unique row per student+month)
        rows = ReadingGoal.query.filter_by(student_id=self.stu_cs.id).all()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].target_books, 1)

        # Invalid goal targets rejected safely
        self.assertEqual(self.client.post("/student/reading-goal", json={"target_books": 0}).status_code, 400)
        self.assertEqual(self.client.post("/student/reading-goal", json={"target_books": 999}).status_code, 400)
        self.assertEqual(self.client.post("/student/reading-goal", json={"target_books": "invalid"}).status_code, 400)
        self._logout()

    # 7 & 9. Charts match real student records & embedded dashboard payload + Phase 9.2 search still works
    def test_05_charts_payload_and_existing_smart_search_intact(self):
        self._student_login("rohan@inst.edu")

        dash_html = self.client.get("/student/dashboard").data.decode("utf-8")
        match = re.search(
            r'<script id="readingInsightsChartData" type="application/json">(.*?)</script>',
            dash_html,
            re.DOTALL,
        )
        self.assertIsNotNone(match, "Embedded Chart.js payload script missing from dashboard")
        chart_json = json.loads(match.group(1))

        # Verify totals across the 6-month chart series match real DB history
        self.assertEqual(sum(chart_json["monthly_activity"]["borrowed"]), 4)
        self.assertEqual(sum(chart_json["monthly_activity"]["returned"]), 2)
        self.assertEqual(chart_json["activity_over_time"]["cumulative_borrowed"][-1], 4)
        self.assertEqual(chart_json["activity_over_time"]["cumulative_returned"][-1], 2)
        self.assertEqual(dict(zip(chart_json["category_distribution"]["labels"], chart_json["category_distribution"]["counts"])), {
            "Computer Science": 3,
            "Artificial Intelligence": 1,
        })
        self.assertEqual(dict(zip(chart_json["author_preferences"]["labels"], chart_json["author_preferences"]["counts"])), {
            "Martin Kleppmann": 3,
            "Ian Goodfellow": 1,
        })

        # Existing Smart Book Search (Phase 9.2) remains functional
        search_res = self.client.get("/student/api/search?q=Learn Python distributed systems").get_json()
        self.assertEqual(search_res["status"], "success")
        self.assertGreater(search_res["total"], 0)
        self.assertIn("Python Systems Design", [b["title"] for b in search_res["books"]])
        self._logout()


if __name__ == "__main__":
    unittest.main()
