"""
Phase 9.1 Test Suite — AI-Powered Book Recommendation Engine.

Tests:
1. New student (cold start) receives popular & available default recommendations.
2. Student with borrowing history receives personalized content + category + collaborative recommendations.
3. Recommendations update dynamically as borrowing history or reading interests change.
4. Unavailable books (0 available copies) are properly identified and never recommended as available.
5. Different students receive distinct personalized recommendations with zero cross-student data leaks.
6. Access control (401 unauthenticated, 403 staff) and empty catalog resilience.
"""

from datetime import date, timedelta
import unittest

from app import create_app, db
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.category import Category
from app.models.student import Student
from app.models.user import User
from app.services.recommendation_service import get_recommendations_for_student


class Phase91RecommendationTestCase(unittest.TestCase):
    """End-to-end verification of Phase 9.1 Hybrid Book Recommendation Engine."""

    def setUp(self):
        self.app = create_app("testing")
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()

        # Staff user for RBAC check
        self.admin = User(full_name="P9 Admin", email="p9admin@inst.edu", role=User.ROLE_ADMIN, is_active=True)
        self.admin.set_password("AdminPass123!")

        # 3 Students: New Student, CS Borrower, Literature Borrower + Collaborative Peer
        self.u_new = User(full_name="New Student", email="newstu@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        self.u_cs = User(full_name="CS Reader", email="csstu@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        self.u_lit = User(full_name="Lit Reader", email="litstu@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        self.u_peer = User(full_name="Peer Reader", email="peer@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        for u in (self.u_new, self.u_cs, self.u_lit, self.u_peer):
            u.set_password("StuPass123!")

        db.session.add_all([self.admin, self.u_new, self.u_cs, self.u_lit, self.u_peer])
        db.session.flush()

        self.stu_new = Student(
            user_id=self.u_new.id, student_id="STU-901", roll_number="R-901",
            department="Literature", academic_year="2026", reading_interests="Novels, Classics",
        )
        self.stu_cs = Student(
            user_id=self.u_cs.id, student_id="STU-902", roll_number="R-902",
            department="Computer Science", academic_year="2026", reading_interests="Python, Algorithms",
        )
        self.stu_lit = Student(
            user_id=self.u_lit.id, student_id="STU-903", roll_number="R-903",
            department="Literature", academic_year="2026",
        )
        self.stu_peer = Student(
            user_id=self.u_peer.id, student_id="STU-904", roll_number="R-904",
            department="Computer Science", academic_year="2026",
        )
        db.session.add_all([self.stu_new, self.stu_cs, self.stu_lit, self.stu_peer])

        self.cat_cs = Category(name="Computer Science")
        self.cat_lit = Category(name="Classic Literature")
        self.cat_hist = Category(name="World History")
        db.session.add_all([self.cat_cs, self.cat_lit, self.cat_hist])
        db.session.flush()

        self.b_cs_1 = Book(
            title="Python Algorithms Handbook",
            isbn="978-9000000101",
            author="Magnus Lie Hetland",
            publisher="Apress",
            category_id=self.cat_cs.id,
            publication_year=2020,
            description="Graph algorithms, dynamic programming and Python data structures.",
            total_copies=5,
            available_copies=4,
        )
        self.b_cs_2 = Book(
            title="Data Structures and Algorithms in Python",
            isbn="978-9000000102",
            author="Michael Goodrich",
            publisher="Wiley",
            category_id=self.cat_cs.id,
            publication_year=2021,
            description="Trees, sorting, graph algorithms, and recursion in Python.",
            total_copies=3,
            available_copies=3,
        )
        self.b_cs_unavail = Book(
            title="Unavailable Algorithms Masterclass",
            isbn="978-9000000103",
            author="Donald Knuth",
            publisher="Addison-Wesley",
            category_id=self.cat_cs.id,
            publication_year=2019,
            description="Deep Python and graph algorithms reference.",
            total_copies=1,
            available_copies=0,  # Unavailable!
        )
        self.b_lit_1 = Book(
            title="Modern World Novels Anthology",
            isbn="978-9000000201",
            author="Clara Brooks",
            publisher="Penguin",
            category_id=self.cat_lit.id,
            publication_year=2018,
            description="Award winning literary fiction and classic novels.",
            total_copies=4,
            available_copies=4,
        )
        self.b_lit_2 = Book(
            title="Victorian Classics Reader",
            isbn="978-9000000202",
            author="Henry James",
            publisher="Oxford",
            category_id=self.cat_lit.id,
            publication_year=2017,
            description="Essays and classic 19th-century literary novels.",
            total_copies=3,
            available_copies=2,
        )
        self.b_hist_1 = Book(
            title="Ancient Civilizations",
            isbn="978-9000000301",
            author="Mary Beard",
            publisher="Cambridge",
            category_id=self.cat_hist.id,
            publication_year=2022,
            description="Mediterranean empires and classical history.",
            total_copies=4,
            available_copies=4,
        )
        db.session.add_all([self.b_cs_1, self.b_cs_2, self.b_cs_unavail, self.b_lit_1, self.b_lit_2, self.b_hist_1])
        db.session.flush()

        today = date.today()
        # CS Reader borrowed b_cs_1; Peer Reader borrowed BOTH b_cs_1 AND b_hist_1 (collaborative link!) + b_lit_1 popularity
        # Lit Reader borrowed b_lit_1 (several peers boosted b_lit_1 popularity for cold-start)
        issues = [
            BookIssue(transaction_code="TXN-P9-01", student_id=self.stu_cs.id, book_id=self.b_cs_1.id, issue_date=today - timedelta(days=20), due_date=today - timedelta(days=6), return_date=today - timedelta(days=7), status=BookIssue.STATUS_RETURNED),
            BookIssue(transaction_code="TXN-P9-02", student_id=self.stu_peer.id, book_id=self.b_cs_1.id, issue_date=today - timedelta(days=15), due_date=today - timedelta(days=1), return_date=today - timedelta(days=2), status=BookIssue.STATUS_RETURNED),
            BookIssue(transaction_code="TXN-P9-03", student_id=self.stu_peer.id, book_id=self.b_cs_2.id, issue_date=today - timedelta(days=10), due_date=today + timedelta(days=4), status=BookIssue.STATUS_ISSUED),
            BookIssue(transaction_code="TXN-P9-04", student_id=self.stu_lit.id, book_id=self.b_lit_1.id, issue_date=today - timedelta(days=12), due_date=today - timedelta(days=1), return_date=today - timedelta(days=1), status=BookIssue.STATUS_RETURNED),
        ]
        db.session.add_all(issues)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _student_login(self, email: str, password: str):
        return self.client.post("/student/login", data={"email": email, "password": password}, follow_redirects=True)

    def _logout(self):
        return self.client.get("/auth/logout", follow_redirects=True)

    # 1. New student receives cold-start popular & interest-aligned available recommendations
    def test_01_new_student_cold_start_recommendations(self):
        self._student_login("newstu@inst.edu", "StuPass123!")

        dash = self.client.get("/student/dashboard")
        self.assertEqual(dash.status_code, 200)
        html = dash.data.decode("utf-8")
        self.assertIn("Recommended For You", html)
        self.assertIn("View Details", html)

        api = self.client.get("/student/api/recommendations?limit=5").get_json()
        self.assertEqual(api["status"], "success")
        self.assertEqual(api["mode"], "cold_start")
        self.assertFalse(api["has_history"])
        self.assertGreater(len(api["recommendations"]), 0)

        # Literature popular pick (Modern World Novels Anthology) should outrank unrelated CS picks for Literature new student
        top_titles = [r["title"] for r in api["recommendations"][:2]]
        self.assertIn("Modern World Novels Anthology", top_titles)
        self._logout()

    # 2 & 4. Personalized recommendations for existing student + unavailable books excluded
    def test_02_personalized_recommendations_and_unavailable_excluded(self):
        self._student_login("csstu@inst.edu", "StuPass123!")

        api = self.client.get("/student/api/recommendations").get_json()
        self.assertEqual(api["mode"], "hybrid")
        self.assertTrue(api["has_history"])

        rec_titles = [r["title"] for r in api["recommendations"]]
        # Must NOT recommend b_cs_1 (already borrowed) or b_cs_unavail (0 available copies)
        self.assertNotIn("Python Algorithms Handbook", rec_titles)
        self.assertNotIn("Unavailable Algorithms Masterclass", rec_titles)
        self.assertEqual(api["unavailable_excluded_count"], 1)

        # Top personalized match should be Data Structures and Algorithms in Python
        self.assertEqual(rec_titles[0], "Data Structures and Algorithms in Python")
        for rec in api["recommendations"]:
            self.assertTrue(rec["is_available"])
            self.assertGreater(rec["available_copies"], 0)
            self.assertTrue(bool(rec["reason"]))
        self._logout()

    # 3. Recommendations update dynamically when borrowing history changes
    def test_03_recommendations_update_on_new_borrow(self):
        before = get_recommendations_for_student(self.stu_new, limit=6)
        self.assertEqual(before["mode"], "cold_start")

        # Now New Student borrows Modern World Novels Anthology -> should switch to hybrid & rank Victorian Classics Reader #1!
        today = date.today()
        db.session.add(
            BookIssue(
                transaction_code="TXN-P9-DYN",
                student_id=self.stu_new.id,
                book_id=self.b_lit_1.id,
                issue_date=today,
                due_date=today + timedelta(days=14),
                status=BookIssue.STATUS_ISSUED,
            )
        )
        db.session.commit()

        after = get_recommendations_for_student(self.stu_new, limit=6)
        self.assertEqual(after["mode"], "hybrid")
        self.assertTrue(after["has_history"])
        after_titles = [r["title"] for r in after["recommendations"]]
        self.assertNotIn("Modern World Novels Anthology", after_titles)
        self.assertEqual(after_titles[0], "Victorian Classics Reader")
        self.assertIn("Classic Literature", after["recommendations"][0]["reason"])

    # 5 & 6. Distinct recommendations per student, RBAC security, and empty DB resilience
    def test_04_distinct_per_student_security_and_empty_catalog(self):
        rec_cs = get_recommendations_for_student(self.stu_cs)["recommendations"]
        rec_lit = get_recommendations_for_student(self.stu_lit)["recommendations"]
        self.assertNotEqual(rec_cs[0]["title"], rec_lit[0]["title"])
        self.assertEqual(rec_cs[0]["title"], "Data Structures and Algorithms in Python")
        self.assertEqual(rec_lit[0]["title"], "Victorian Classics Reader")

        # Student reading_interests profile field updates properly
        self._student_login("litstu@inst.edu", "StuPass123!")
        self.client.post(
            "/student/profile/update",
            data={"full_name": "Lit Reader", "phone_number": "", "reading_interests": "History, Empires"},
            follow_redirects=True,
        )
        db.session.refresh(self.stu_lit)
        self.assertEqual(self.stu_lit.reading_interests, "History, Empires")
        self._logout()

        # API security: unauthenticated 401, Admin 403, no peer names leaked in JSON
        self.assertEqual(self.client.get("/student/api/recommendations").status_code, 401)
        self.client.post("/auth/login", data={"email": "p9admin@inst.edu", "password": "AdminPass123!"})
        self.assertEqual(self.client.get("/student/api/recommendations").status_code, 403)
        self._logout()

        self._student_login("csstu@inst.edu", "StuPass123!")
        raw_json = self.client.get("/student/api/recommendations").data.decode("utf-8")
        self.assertNotIn("Peer Reader", raw_json)
        self.assertNotIn("peer@inst.edu", raw_json)

        # Empty catalog handled cleanly without crash
        BookIssue.query.delete()
        Book.query.delete()
        db.session.commit()
        dash_empty = self.client.get("/student/dashboard")
        self.assertEqual(dash_empty.status_code, 200)
        self.assertIn(b"No available recommendations right now", dash_empty.data)
        self._logout()


if __name__ == "__main__":
    unittest.main()
