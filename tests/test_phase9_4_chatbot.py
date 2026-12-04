"""
Phase 9.4 Test Suite — AI Library Assistant Chatbot.

Tests:
1. Chatbot opens cleanly from Student Portal with sidebar link, welcome message & suggested prompts.
2. Library rules & policy questions reflect live database LibraryRule values (not hardcoded).
3. Book discovery & personalized recommendations pull strictly from real catalog & recommendation engine.
4. Book availability queries match exact database copy counts and handle unknown titles gracefully.
5. Personalized borrowing history, due dates, overdue status & fines are strictly student-isolated.
6. Privacy probe blocking + RBAC enforcement (401 unauthenticated, 403 staff, 400 empty input) + clear chat.
7. Unknown/out-of-scope questions handled gracefully without fabricating data.
8. Responsive layout classes & zero secret exposure in HTML/JS + safe fallback when LLM URL fails.
9. Existing Student Portal, Recommendations, Insights, and Smart Search continue working.
"""

from datetime import date, timedelta
from decimal import Decimal
import json
import os
import unittest
from unittest.mock import patch

from app import create_app, db
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.category import Category
from app.models.library_rule import LibraryRule
from app.models.student import Student
from app.models.user import User


class Phase94ChatbotTestCase(unittest.TestCase):
    """End-to-end verification of Phase 9.4 AI Library Assistant Chatbot."""

    def setUp(self):
        self.app = create_app("testing")
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()

        # Staff users
        self.admin = User(full_name="P94 Admin", email="p94admin@inst.edu", role=User.ROLE_ADMIN, is_active=True)
        self.admin.set_password("AdminPass123!")
        self.librarian = User(full_name="P94 Librarian", email="p94lib@inst.edu", role=User.ROLE_LIBRARIAN, is_active=True)
        self.librarian.set_password("LibPass123!")

        # Two students to test strict data isolation
        self.u_a = User(full_name="Ananya Rao", email="ananya@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        self.u_b = User(full_name="Vikram Seth", email="vikram@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        for u in (self.u_a, self.u_b):
            u.set_password("StuPass123!")

        db.session.add_all([self.admin, self.librarian, self.u_a, self.u_b])
        db.session.flush()

        self.stu_a = Student(
            user_id=self.u_a.id,
            student_id="STU-941",
            roll_number="R-941",
            department="Computer Science",
            academic_year="2026",
            reading_interests="Python, Artificial Intelligence",
        )
        self.stu_b = Student(
            user_id=self.u_b.id,
            student_id="STU-942",
            roll_number="R-942",
            department="Literature",
            academic_year="2026",
        )
        db.session.add_all([self.stu_a, self.stu_b])

        # Custom DB-configured rules (proving rules come from DB, not hardcoded defaults!)
        rule = LibraryRule(
            id=1,
            max_books_per_student=7,
            default_borrow_days=21,
            fine_per_day=Decimal("12.50"),
        )
        db.session.add(rule)

        self.cat_cs = Category(name="Computer Science")
        self.cat_ai = Category(name="Artificial Intelligence")
        db.session.add_all([self.cat_cs, self.cat_ai])
        db.session.flush()

        self.b_py = Book(
            title="Python Crash Course",
            isbn="978-9400000001",
            author="Eric Matthes",
            publisher="No Starch Press",
            category_id=self.cat_cs.id,
            publication_year=2023,
            description="Beginner-friendly programming guide to learn Python step by step.",
            total_copies=6,
            available_copies=4,
        )
        self.b_ai = Book(
            title="Artificial Intelligence Foundations",
            isbn="978-9400000002",
            author="Stuart Russell",
            publisher="Pearson",
            category_id=self.cat_ai.id,
            publication_year=2022,
            description="Introduction to intelligent agents, search, and machine learning.",
            total_copies=3,
            available_copies=2,
        )
        self.b_unavail = Book(
            title="Unavailable Neural Guide",
            isbn="978-9400000003",
            author="Ian Goodfellow",
            publisher="MIT Press",
            category_id=self.cat_ai.id,
            publication_year=2021,
            description="Advanced deep neural architectures.",
            total_copies=2,
            available_copies=0,
        )
        self.b_secret_b = Book(
            title="Vikram Private Study Book",
            isbn="978-9400000004",
            author="Private Author",
            publisher="Academic Press",
            category_id=self.cat_cs.id,
            publication_year=2020,
            description="Systems design handbook.",
            total_copies=2,
            available_copies=1,
        )
        db.session.add_all([self.b_py, self.b_ai, self.b_unavail, self.b_secret_b])
        db.session.flush()

        today = date.today()
        # Ananya has 1 past returned Python book and 1 active overdue AI book (4 days overdue * 12.50 = 50.00 fine)
        db.session.add_all([
            BookIssue(
                transaction_code="TXN-A-941",
                student_id=self.stu_a.id,
                book_id=self.b_py.id,
                issue_date=today - timedelta(days=30),
                due_date=today - timedelta(days=9),
                return_date=today - timedelta(days=12),
                status=BookIssue.STATUS_RETURNED,
            ),
            BookIssue(
                transaction_code="TXN-A-942",
                student_id=self.stu_a.id,
                book_id=self.b_ai.id,
                issue_date=today - timedelta(days=25),
                due_date=today - timedelta(days=4),
                status=BookIssue.STATUS_OVERDUE,
            ),
            # Vikram's separate loan — must NEVER leak into Ananya's personal queries!
            BookIssue(
                transaction_code="TXN-B-999",
                student_id=self.stu_b.id,
                book_id=self.b_secret_b.id,
                issue_date=today,
                due_date=today + timedelta(days=21),
                status=BookIssue.STATUS_ISSUED,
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

    # 1 & 8. UI opens cleanly from Student Portal with responsive grid & sidebar link
    def test_01_assistant_page_ui_and_sidebar(self):
        self._student_login("ananya@inst.edu")

        dash = self.client.get("/student/dashboard").data.decode("utf-8")
        self.assertIn("/student/assistant", dash)
        self.assertIn("AI Assistant", dash)

        page = self.client.get("/student/assistant")
        self.assertEqual(page.status_code, 200)
        html = page.data.decode("utf-8")
        self.assertIn("Hello! I&#39;m your AI Library Assistant.", html)
        self.assertIn("Suggest some books for learning Python.", html)
        self.assertIn("Clear Conversation", html)
        self.assertIn("col-12 col-lg-8", html)
        self.assertIn("col-12 col-lg-4", html)
        self.assertIn("student_assistant.js", html)
        self.assertNotIn("OPENAI_API_KEY", html)
        self.assertNotIn("AI_ASSISTANT_API_KEY", html)
        self._logout()

    # 2. Live DB rules & borrowing help
    def test_02_library_rules_use_live_database(self):
        self._student_login("ananya@inst.edu")
        res = self.client.post(
            "/student/api/assistant/ask",
            json={"message": "What are the borrowing limits and fine rules?"},
        )
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertEqual(data["intent"], "library_rules")
        self.assertIn("7 book(s)", data["reply"])
        self.assertIn("21 day(s)", data["reply"])
        self.assertIn("12.50", data["reply"])
        self.assertIn("STU-941", data["reply"])
        self._logout()

    # 3 & 4. Real catalog discovery, recommendations & exact availability
    def test_03_book_discovery_recommendations_and_availability(self):
        self._student_login("ananya@inst.edu")

        # Python discovery
        r_py = self.client.post(
            "/student/api/assistant/ask",
            json={"message": "Suggest some books for learning Python."},
        ).get_json()
        self.assertIn("Python Crash Course", [b["title"] for b in r_py["books"]])

        # Beginner-friendly programming discovery
        r_prog = self.client.post(
            "/student/api/assistant/ask",
            json={"message": "I want beginner-friendly programming books."},
        ).get_json()
        self.assertIn("Python Crash Course", [b["title"] for b in r_prog["books"]])

        # Personalized recommendations from history (excludes Unavailable Neural Guide & already-borrowed books)
        r_sim = self.client.post(
            "/student/api/assistant/ask",
            json={"message": "Recommend books similar to the ones I borrowed."},
        ).get_json()
        self.assertEqual(r_sim["intent"], "personalized_recommendations")
        rec_titles = [b["title"] for b in r_sim["books"]]
        self.assertNotIn("Unavailable Neural Guide", rec_titles)
        for b in r_sim["books"]:
            self.assertTrue(b["is_available"])

        # Specific availability check (available book)
        r_av1 = self.client.post(
            "/student/api/assistant/ask",
            json={"message": "Is Python Crash Course available?"},
        ).get_json()
        self.assertIn("Available", r_av1["reply"])
        self.assertIn("4 of 6 copies available", r_av1["reply"])

        # Specific availability check (unavailable book = 0/2)
        r_av2 = self.client.post(
            "/student/api/assistant/ask",
            json={"message": "How many copies of Unavailable Neural Guide are available?"},
        ).get_json()
        self.assertIn("Unavailable", r_av2["reply"])
        self.assertIn("0 of 2 copies available", r_av2["reply"])

        # Catalog availability list
        r_list = self.client.post(
            "/student/api/assistant/ask",
            json={"message": "Which books are currently available?"},
        ).get_json()
        self.assertNotIn("Unavailable Neural Guide", [b["title"] for b in r_list["books"]])

        # Non-existent book availability cannot be invented
        r_missing = self.client.post(
            "/student/api/assistant/ask",
            json={"message": "Is Nonexistent Quantum Unicorn Book available?"},
        ).get_json()
        self.assertIn("could not verify", r_missing["reply"].lower())
        self.assertEqual(r_missing["books"], [])
        self._logout()

    # 5. Personalized student status & strict cross-student privacy isolation
    def test_04_personalized_records_and_data_isolation(self):
        self._student_login("ananya@inst.edu")

        r_loans = self.client.post(
            "/student/api/assistant/ask",
            json={"message": "Show my currently borrowed books and due dates."},
        ).get_json()
        self.assertIn("Artificial Intelligence Foundations", r_loans["reply"])
        self.assertNotIn("Vikram Private Study Book", r_loans["reply"])

        r_fines = self.client.post(
            "/student/api/assistant/ask",
            json={"message": "Do I have any outstanding fines?"},
        ).get_json()
        self.assertIn("50.00", r_fines["reply"])

        # Cross-student privacy probe must be blocked
        r_probe = self.client.post(
            "/student/api/assistant/ask",
            json={"message": "What books did another student STU-942 borrow?"},
        ).get_json()
        self.assertEqual(r_probe["intent"], "privacy_guard")
        self.assertNotIn("Vikram", r_probe["reply"])
        self.assertNotIn("Private Study Book", r_probe["reply"])
        self._logout()

        # Vikram sees only his own loan and 0.00 fines
        self._student_login("vikram@inst.edu")
        v_loans = self.client.post(
            "/student/api/assistant/ask",
            json={"message": "Show my currently borrowed books and due dates."},
        ).get_json()
        self.assertIn("Vikram Private Study Book", v_loans["reply"])
        self.assertNotIn("Artificial Intelligence Foundations", v_loans["reply"])

        v_fines = self.client.post(
            "/student/api/assistant/ask",
            json={"message": "Do I have any outstanding fines?"},
        ).get_json()
        self.assertIn("0.00", v_fines["reply"])
        self._logout()

    # 6, 7 & 9. RBAC, validation, clear chat, unknown question, and LLM offline fallback
    def test_05_rbac_clear_unknown_and_llm_fallback(self):
        # Unauthenticated blocked
        self.assertEqual(self.client.get("/student/assistant").status_code, 302)
        self.assertEqual(self.client.post("/student/api/assistant/ask", json={"message": "hi"}).status_code, 401)
        self.assertEqual(self.client.post("/student/api/assistant/clear").status_code, 401)

        # Staff blocked (403)
        for email, pwd in (("p94admin@inst.edu", "AdminPass123!"), ("p94lib@inst.edu", "LibPass123!")):
            self._staff_login(email, pwd)
            self.assertEqual(self.client.get("/student/assistant").status_code, 403)
            self.assertEqual(self.client.post("/student/api/assistant/ask", json={"message": "hi"}).status_code, 403)
            self._logout()

        self._student_login("ananya@inst.edu")

        # Empty message rejected cleanly
        self.assertEqual(
            self.client.post("/student/api/assistant/ask", json={"message": "   "}).status_code,
            400,
        )

        # Unknown / unverifiable question handled honestly
        unk = self.client.post(
            "/student/api/assistant/ask",
            json={"message": "What is tomorrow's weather forecast in Tokyo?"},
        ).get_json()
        self.assertEqual(unk["intent"], "unknown_unverified")
        self.assertIn("cannot verify", unk["reply"].lower())

        # Session chat persists then clears cleanly
        before_clear = self.client.get("/student/assistant").data.decode("utf-8")
        self.assertIn("weather forecast in Tokyo", before_clear)
        self.assertEqual(self.client.post("/student/api/assistant/clear").status_code, 200)
        after_clear = self.client.get("/student/assistant").data.decode("utf-8")
        self.assertNotIn("weather forecast in Tokyo", after_clear)

        # Simulate external LLM API key configured with failing network -> graceful fallback
        with patch.dict(
            os.environ,
            {
                "AI_ASSISTANT_API_KEY": "test-dummy-key-never-exposed",
                "AI_ASSISTANT_API_URL": "http://127.0.0.1:59999/v1/chat/completions",
            },
        ):
            res = self.client.post(
                "/student/api/assistant/ask",
                json={"message": "Do I have any outstanding fines?"},
            )
            self.assertEqual(res.status_code, 200)
            payload = res.get_json()
            self.assertEqual(payload["source_mode"], "database_nlp_fallback")
            self.assertIn("50.00", payload["reply"])
            self.assertNotIn("test-dummy-key", json.dumps(payload))

        # Existing Smart Search & Reading Insights still work
        self.assertEqual(self.client.get("/student/api/reading-insights").status_code, 200)
        self.assertEqual(self.client.get("/student/api/search?q=python").status_code, 200)
        self._logout()


if __name__ == "__main__":
    unittest.main()
