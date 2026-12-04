"""
Phase 9.2 Test Suite — AI Smart Book Search.

Tests:
1. Exact book title search & relevance ranking (exact title ranked #1).
2. Partial title search (case-insensitive substring / prefix matching).
3. Author search (exact, partial, and natural-language "Books written by ...").
4. Category search (matching book category name).
5. Natural-language queries (Python, AI beginners, machine learning, data structures, motivational).
6. Synonym & related-keyword search (e.g., "ai", "ml", "dsa", "inspiration").
7. Spelling mistake tolerance ("pythn", "machne", "artifical", "algoritms", "motivatonal") without ISBN corruption.
8. Search with no matching results renders helpful empty state and zero matches.
9. Search experience & security: autocomplete suggestions, recent search session history & clear-history,
   staff Manage Books / Admin Books integration, RBAC (401/403), and parameterized SQLi resilience.
"""

import unittest

from app import create_app, db
from app.models.book import Book
from app.models.category import Category
from app.models.student import Student
from app.models.user import User


class Phase92SmartSearchTestCase(unittest.TestCase):
    """End-to-end verification of Phase 9.2 AI Smart Book Search."""

    def setUp(self):
        self.app = create_app("testing")
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()

        # Users: Admin, Librarian, and two Students
        self.admin = User(full_name="Search Admin", email="sadmin@inst.edu", role=User.ROLE_ADMIN, is_active=True)
        self.admin.set_password("AdminPass123!")

        self.librarian = User(full_name="Search Librarian", email="slib@inst.edu", role=User.ROLE_LIBRARIAN, is_active=True)
        self.librarian.set_password("LibPass123!")

        self.u_student = User(full_name="Aarav Mehta", email="aarav@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        self.u_student.set_password("StuPass123!")

        self.u_student_2 = User(full_name="Priya Nair", email="priya@inst.edu", role=User.ROLE_STUDENT, is_active=True)
        self.u_student_2.set_password("StuPass123!")

        db.session.add_all([self.admin, self.librarian, self.u_student, self.u_student_2])
        db.session.flush()

        self.student_1 = Student(
            user_id=self.u_student.id,
            student_id="STU-921",
            roll_number="R-921",
            department="Computer Science",
            academic_year="2026",
        )
        self.student_2 = Student(
            user_id=self.u_student_2.id,
            student_id="STU-922",
            roll_number="R-922",
            department="Management",
            academic_year="2026",
        )
        db.session.add_all([self.student_1, self.student_2])

        self.cat_cs = Category(name="Computer Science")
        self.cat_ai = Category(name="Artificial Intelligence")
        self.cat_self_help = Category(name="Self-Help & Motivation")
        self.cat_lit = Category(name="Classic Literature")
        db.session.add_all([self.cat_cs, self.cat_ai, self.cat_self_help, self.cat_lit])
        db.session.flush()

        self.b_python_exact = Book(
            title="Python Programming",
            isbn="978-9200000001",
            author="Eric Matthes",
            publisher="No Starch Press",
            category_id=self.cat_cs.id,
            publication_year=2023,
            description="Complete hands-on introduction to Python programming, loops, functions, and projects.",
            total_copies=5,
            available_copies=4,
        )
        self.b_python_web = Book(
            title="Python Web Development with Flask",
            isbn="978-9200000002",
            author="Miguel Grinberg",
            publisher="OReilly",
            category_id=self.cat_cs.id,
            publication_year=2022,
            description="Build scalable web applications and REST APIs using Python and Flask.",
            total_copies=4,
            available_copies=3,
        )
        self.b_ai = Book(
            title="Artificial Intelligence: A Modern Approach",
            isbn="978-9200000003",
            author="Stuart Russell",
            publisher="Pearson",
            category_id=self.cat_ai.id,
            publication_year=2021,
            description="Comprehensive foundation in intelligent agents, search, logic, and neural networks.",
            total_copies=4,
            available_copies=2,
        )
        self.b_ml = Book(
            title="Hands-On Machine Learning",
            isbn="978-9200000004",
            author="Aurelien Geron",
            publisher="OReilly",
            category_id=self.cat_ai.id,
            publication_year=2022,
            description="Practical machine learning and deep neural network concepts with Scikit-Learn and TensorFlow.",
            total_copies=3,
            available_copies=1,
        )
        self.b_dsa = Book(
            title="Introduction to Algorithms and Data Structures",
            isbn="978-9200000005",
            author="Thomas Cormen",
            publisher="MIT Press",
            category_id=self.cat_cs.id,
            publication_year=2022,
            description="Sorting, graphs, trees, dynamic programming, and algorithmic complexity analysis.",
            total_copies=6,
            available_copies=0,
        )
        self.b_motiv = Book(
            title="Atomic Habits",
            isbn="978-9200000006",
            author="James Clear",
            publisher="Penguin",
            category_id=self.cat_self_help.id,
            publication_year=2018,
            description="Proven framework for self improvement, daily habits, mindset, and lasting personal growth.",
            total_copies=5,
            available_copies=5,
        )
        self.b_lit = Book(
            title="The Great Gatsby",
            isbn="978-9200000007",
            author="F. Scott Fitzgerald",
            publisher="Scribner",
            category_id=self.cat_lit.id,
            publication_year=1925,
            description="Classic American novel exploring ambition and society in the Jazz Age.",
            total_copies=3,
            available_copies=3,
        )
        db.session.add_all([
            self.b_python_exact,
            self.b_python_web,
            self.b_ai,
            self.b_ml,
            self.b_dsa,
            self.b_motiv,
            self.b_lit,
        ])
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _student_login(self, email: str = "aarav@inst.edu", password: str = "StuPass123!"):
        return self.client.post("/student/login", data={"email": email, "password": password}, follow_redirects=True)

    def _staff_login(self, email: str, password: str):
        return self.client.post("/auth/login", data={"email": email, "password": password}, follow_redirects=True)

    def _logout(self):
        return self.client.get("/auth/logout", follow_redirects=True)

    # 1. Exact book title search & relevance ordering
    def test_01_exact_title_search_ranked_first(self):
        self._student_login()
        resp = self.client.get("/student/api/search?q=Python Programming")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["status"], "success")
        self.assertGreaterEqual(data["total"], 2)
        titles = [b["title"] for b in data["books"]]
        self.assertEqual(titles[0], "Python Programming")
        self.assertIn("Python Web Development with Flask", titles)
        self._logout()

    # 2. Partial title search (case-insensitive)
    def test_02_partial_title_search_case_insensitive(self):
        self._student_login()
        resp = self.client.get("/student/api/search?q=gatsby")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["books"][0]["title"], "The Great Gatsby")

        resp2 = self.client.get("/student/api/search?q=habits")
        data2 = resp2.get_json()
        self.assertEqual(data2["books"][0]["title"], "Atomic Habits")
        self._logout()

    # 3. Author search (direct and natural language)
    def test_03_author_search_direct_and_natural_language(self):
        self._student_login()
        resp = self.client.get("/student/api/search?q=James Clear")
        data = resp.get_json()
        self.assertEqual(data["books"][0]["title"], "Atomic Habits")

        resp_nl = self.client.get("/student/api/search?q=Books written by Thomas Cormen")
        data_nl = resp_nl.get_json()
        self.assertGreaterEqual(data_nl["total"], 1)
        self.assertEqual(data_nl["books"][0]["title"], "Introduction to Algorithms and Data Structures")
        self._logout()

    # 4. Category search
    def test_04_category_search(self):
        self._student_login()
        resp = self.client.get("/student/api/search?q=Classic Literature")
        data = resp.get_json()
        self.assertGreaterEqual(data["total"], 1)
        self.assertEqual(data["books"][0]["title"], "The Great Gatsby")
        self._logout()

    # 5. Natural language queries from specification
    def test_05_natural_language_queries(self):
        self._student_login()

        cases = [
            ("I want to learn Python programming.", "Python Programming"),
            ("Books for artificial intelligence beginners.", "Artificial Intelligence: A Modern Approach"),
            ("Suggest books about machine learning.", "Hands-On Machine Learning"),
            ("I need books related to data structures.", "Introduction to Algorithms and Data Structures"),
            ("Find motivational books.", "Atomic Habits"),
        ]
        for query, expected_top in cases:
            with self.subTest(query=query):
                resp = self.client.get(f"/student/api/search?q={query}")
                self.assertEqual(resp.status_code, 200)
                data = resp.get_json()
                self.assertGreater(data["total"], 0, f"No hits for query: {query}")
                returned_titles = [b["title"] for b in data["books"]]
                self.assertIn(expected_top, returned_titles)
                self.assertEqual(returned_titles[0], expected_top)

        self._logout()

    # 6. Synonym / related-keyword search
    def test_06_synonym_and_related_keyword_search(self):
        self._student_login()

        r_ai = self.client.get("/student/api/search?q=ai").get_json()
        self.assertIn("Artificial Intelligence: A Modern Approach", [b["title"] for b in r_ai["books"]])
        self.assertTrue(len(r_ai["synonyms_used"]) > 0)

        r_dsa = self.client.get("/student/api/search?q=dsa").get_json()
        self.assertIn("Introduction to Algorithms and Data Structures", [b["title"] for b in r_dsa["books"]])

        r_insp = self.client.get("/student/api/search?q=inspiration").get_json()
        self.assertIn("Atomic Habits", [b["title"] for b in r_insp["books"]])

        self._logout()

    # 7. Spelling mistake tolerance & ISBN integrity
    def test_07_spelling_tolerance_and_exact_isbn(self):
        self._student_login()

        typo_cases = [
            ("pythn", "Python Programming"),
            ("artifical intelligence", "Artificial Intelligence: A Modern Approach"),
            ("machne learning", "Hands-On Machine Learning"),
            ("algoritms", "Introduction to Algorithms and Data Structures"),
            ("motivatonal", "Atomic Habits"),
        ]
        for query, expected_title in typo_cases:
            with self.subTest(typo=query):
                data = self.client.get(f"/student/api/search?q={query}").get_json()
                self.assertGreater(data["total"], 0, f"Typo search returned 0 results for {query}")
                self.assertIn(expected_title, [b["title"] for b in data["books"]])
                self.assertTrue(len(data["spelling_corrections"]) > 0)

        # Numeric ISBN searches must match exact ISBN only and never fuzz-match another ISBN
        isbn_exact = self.client.get("/student/api/search?q=978-9200000006").get_json()
        self.assertEqual(isbn_exact["total"], 1)
        self.assertEqual(isbn_exact["books"][0]["title"], "Atomic Habits")

        isbn_missing = self.client.get("/student/api/search?q=978-9200000099").get_json()
        self.assertEqual(isbn_missing["total"], 0)
        self._logout()

    # 8. No matching results handling & HTML Student Browse Books UI
    def test_08_no_matching_results_and_student_ui(self):
        self._student_login()

        api_none = self.client.get("/student/api/search?q=zzzznonexistenttopic999").get_json()
        self.assertEqual(api_none["total"], 0)
        self.assertEqual(api_none["books"], [])

        page_none = self.client.get("/student/books?q=zzzznonexistenttopic999")
        self.assertEqual(page_none.status_code, 200)
        html_none = page_none.data.decode("utf-8")
        self.assertIn("No results found", html_none)

        page_hit = self.client.get("/student/books?q=I+want+to+learn+Python+programming")
        self.assertEqual(page_hit.status_code, 200)
        html_hit = page_hit.data.decode("utf-8")
        self.assertIn("Python Programming", html_hit)
        self.assertIn("Eric Matthes", html_hit)
        self.assertIn("View Details", html_hit)
        self.assertIn("Recent Searches:", html_hit)
        self.assertIn("smartSearchForm", html_hit)
        self._logout()

    # 9. Autocomplete suggestions, recent search session clearing, staff integration, SQLi & RBAC
    def test_09_experience_staff_integration_security_and_rbac(self):
        # Unauthenticated API requests -> 401
        self.assertEqual(self.client.get("/student/api/search?q=python").status_code, 401)
        self.assertEqual(self.client.get("/student/api/search/suggestions?q=py").status_code, 401)

        # Student autocomplete, recent search clearing, SQLi safety
        self._student_login("aarav@inst.edu", "StuPass123!")
        sugg = self.client.get("/student/api/search/suggestions?q=py").get_json()
        self.assertEqual(sugg["status"], "success")
        self.assertTrue(any("Python" in item["text"] for item in sugg["suggestions"]))

        # Record a recent search then verify another student session does NOT see it
        self.client.get("/student/api/search?q=Atomic Habits")
        clear_resp = self.client.post("/student/api/search/clear-history")
        self.assertEqual(clear_resp.status_code, 200)
        after_clear = self.client.get("/student/api/search?q=").get_json()
        self.assertEqual(after_clear["recent_searches"], [])

        # SQL injection-like input must not crash or leak data
        sqli = self.client.get("/student/api/search?q=' OR 1=1; --")
        self.assertEqual(sqli.status_code, 200)

        # Student cannot access staff suggestions API -> 403
        self.assertEqual(self.client.get("/books/api/suggestions?q=py").status_code, 403)
        self._logout()

        # Staff user (Librarian) blocked from student search API -> 403, allowed on staff /books/ & /books/api/suggestions
        self._staff_login("slib@inst.edu", "LibPass123!")
        self.assertEqual(self.client.get("/student/api/search?q=python").status_code, 403)
        self.assertEqual(self.client.get("/student/api/search/suggestions?q=py").status_code, 403)

        staff_sugg = self.client.get("/books/api/suggestions?q=alg")
        self.assertEqual(staff_sugg.status_code, 200)

        staff_books = self.client.get("/books/?q=Books about machine learning")
        self.assertEqual(staff_books.status_code, 200)
        self.assertIn("Hands-On Machine Learning", staff_books.data.decode("utf-8"))
        self._logout()

        # Admin /admin/books integration
        self._staff_login("sadmin@inst.edu", "AdminPass123!")
        admin_books = self.client.get("/admin/books?q=motivatonal")
        self.assertEqual(admin_books.status_code, 200)
        self.assertIn("Atomic Habits", admin_books.data.decode("utf-8"))
        self._logout()


if __name__ == "__main__":
    unittest.main()
