"""
AI Library Assistant Service (Phase 9.4).

Database-grounded Student Assistant combining:
- Existing SLMS Smart Book Search (`smart_search_books`) for natural-language book discovery & availability
- Existing SLMS Hybrid Recommendation Engine (`get_recommendations_for_student`)
- Live borrowing rules (`LibraryRule.get_active_rules()`)
- Strictly student-isolated borrowing, overdue, and fine records (`student.id`)
- Optional server-side LLM prose synthesis when `AI_ASSISTANT_API_KEY` is configured in
  environment variables, with deterministic database-grounded fallback at all times.

Never invents books, availability copy counts, due dates, fines, or policies.
"""

from datetime import datetime, timezone
import json
import os
import re
from typing import Any, Optional
import urllib.error
import urllib.request

from sqlalchemy.orm import joinedload

from app.models.book import Book
from app.models.library_rule import LibraryRule
from app.models.student import Student
from app.services.reading_intelligence_service import get_student_reading_insights
from app.services.recommendation_service import get_recommendations_for_student
from app.services.smart_search_service import sanitize_search_query, smart_search_books
from app.services.student_portal_service import (
    get_student_borrowing_history,
    get_student_fines_summary,
)


MAX_CHAT_MESSAGE_LENGTH = 500

WELCOME_MESSAGE = (
    "Hello! I'm your AI Library Assistant. I can help you discover books, check "
    "availability, understand library rules, and explore your reading history."
)

SUGGESTED_QUESTIONS = [
    "Suggest some books for learning Python.",
    "Show me books related to Artificial Intelligence.",
    "Recommend books similar to the ones I borrowed.",
    "Which books are currently available?",
    "What are the borrowing limits and fine rules?",
    "Show my currently borrowed books and due dates.",
    "Do I have any outstanding fines?",
]

AVAILABILITY_PREFIX_RE = re.compile(
    r"\b(is|are|check|how many|copies|copy|available|availability|in stock|left|remaining|for|of|there|any|this|book|books|currently|right now|please|tell me)\b",
    re.IGNORECASE,
)

DISCOVERY_INTENT_WORDS = {
    "suggest", "recommend", "find", "show", "looking", "learn", "beginner",
    "friendly", "about", "related", "books", "book", "topic", "subject",
    "programming", "python", "ai", "ml", "machine", "learning", "data",
    "structures", "algorithms", "database", "databases", "fiction", "novel",
    "author", "written", "similar", "read", "reading", "discover", "catalog",
}


def sanitize_chat_message(raw_message: Optional[str]) -> str:
    """Normalize whitespace and clamp user prompt length safely."""
    if not raw_message:
        return ""
    cleaned = " ".join(str(raw_message).strip().split())
    return cleaned[:MAX_CHAT_MESSAGE_LENGTH]


def _serialize_book_card(book: Book) -> dict[str, Any]:
    """Build a safe, non-fabricated book metadata dictionary for chat responses."""
    return {
        "id": book.id,
        "title": book.title,
        "author": book.author,
        "isbn": book.isbn,
        "category": book.category.name if book.category else "General",
        "cover_image": book.cover_image,
        "available_copies": int(book.available_copies or 0),
        "total_copies": int(book.total_copies or 0),
        "is_available": bool(book.is_available),
        "status_label": book.status_label,
    }


def _serialize_rec_card(rec: dict[str, Any]) -> dict[str, Any]:
    """Normalize recommendation engine output into the assistant book card shape."""
    return {
        "id": rec["id"],
        "title": rec["title"],
        "author": rec["author"],
        "isbn": rec["isbn"],
        "category": rec["category"],
        "cover_image": rec.get("cover_image"),
        "available_copies": int(rec["available_copies"]),
        "total_copies": int(rec["total_copies"]),
        "is_available": bool(rec["is_available"]),
        "status_label": rec.get("status_label", "Available" if rec["is_available"] else "Unavailable"),
        "reason": rec.get("reason", ""),
    }


def _looks_like_other_student_probe(low: str) -> bool:
    """Detect attempts to ask about another student's private library records."""
    other_markers = (
        "other student", "another student", "someone else", "classmate",
        "friend's book", "friend borrowed", "friends book", "who borrowed",
        "stu-", "all students borrow",
    )
    if any(marker in low for marker in other_markers):
        return True
    if re.search(r"\b(other|another)\s+student", low):
        return True
    return False


def _maybe_polish_with_llm(question: str, grounded_facts: str, default_reply: str) -> tuple[str, str]:
    """
    Optionally refine verified assistant prose via an environment-configured LLM endpoint.
    Always passes verified DB facts and falls back deterministically if unconfigured or offline.
    """
    api_key = (os.environ.get("AI_ASSISTANT_API_KEY") or os.environ.get("OPENAI_API_KEY") or "").strip()
    if not api_key:
        return default_reply, "database_nlp"

    api_url = (
        os.environ.get("AI_ASSISTANT_API_URL") or "https://api.openai.com/v1/chat/completions"
    ).strip()
    model_name = (os.environ.get("AI_ASSISTANT_MODEL") or "gpt-4o-mini").strip()

    system_prompt = (
        "You are the SLMS Student Library Assistant. Rewrite the response clearly and concisely "
        "using ONLY the verified database facts provided below. Never invent books, availability, "
        "copy counts, policies, fines, or student records. If something is missing, say it cannot be verified."
    )
    payload = {
        "model": model_name,
        "temperature": 0.2,
        "max_tokens": 350,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"Student question: {question}\n\nVerified database facts:\n{grounded_facts}"},
        ],
    }

    req = urllib.request.Request(
        api_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        content = (
            raw.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
            .strip()
        )
        if content:
            return content, "llm_grounded"
    except (urllib.error.URLError, TimeoutError, ValueError, KeyError, IndexError):
        pass

    return default_reply, "database_nlp_fallback"


def generate_assistant_response(student: Student, raw_message: str) -> dict[str, Any]:
    """
    Generate a verified, student-scoped chatbot reply strictly grounded in live SLMS records.
    """
    question = sanitize_chat_message(raw_message)
    if not question:
        raise ValueError("Please enter a question or message for the assistant.")

    low = question.lower()
    tokens = set(re.findall(r"[a-z0-9]+", low))

    # 1. Strict cross-student privacy protection
    if _looks_like_other_student_probe(low):
        reply = (
            "For student privacy, I can only access your own borrowing records, due dates, "
            "fines, and personalized recommendations. I cannot view or share any other student's activity."
        )
        return {
            "reply": reply,
            "intent": "privacy_guard",
            "source_mode": "database_nlp",
            "books": [],
            "timestamp": datetime.now(timezone.utc).strftime("%H:%M UTC"),
        }

    # 2. Greeting / Capabilities overview
    if tokens <= {"hi", "hello", "hey", "greetings", "help", "menu", "start"} or low in {
        "what can you do",
        "what can you do?",
        "how can you help",
        "how can you help?",
    }:
        return {
            "reply": (
                f"{WELCOME_MESSAGE} You can ask me for topic recommendations, check exact copy "
                "availability, review live borrowing & fine rules, or inspect your active loans and fines."
            ),
            "intent": "greeting",
            "source_mode": "database_nlp",
            "books": [],
            "timestamp": datetime.now(timezone.utc).strftime("%H:%M UTC"),
        }

    # 3. Personalized student status: fines
    if any(w in tokens for w in ("fine", "fines", "penalty", "penalties", "owe", "payment", "payments", "paid")) and not any(
        w in tokens for w in ("rule", "rules", "policy", "policies", "rate", "daily", "per")
    ):
        fines = get_student_fines_summary(student)
        if fines["has_outstanding"]:
            unpaid_items = [item for item in fines["fine_items"] if not item["is_settled"]]
            details = "; ".join(
                f"{it['book_title']} ({it['outstanding_amount']} unpaid — {it['reason']})"
                for it in unpaid_items[:4]
            )
            default_reply = (
                f"You currently have an outstanding fine balance of {fines['outstanding_total']} "
                f"(paid to date: {fines['paid_total']}). Itemized pending balance(s): {details}."
            )
        else:
            default_reply = (
                f"You currently have 0.00 in outstanding fines (total paid to date: {fines['paid_total']})."
            )
        reply, mode = _maybe_polish_with_llm(question, default_reply, default_reply)
        return {
            "reply": reply,
            "intent": "student_fines",
            "source_mode": mode,
            "books": [],
            "timestamp": datetime.now(timezone.utc).strftime("%H:%M UTC"),
        }

    # 4. Library rules, borrowing policies, limits, return process & daily fine rate (DB-backed)
    rules_keywords = {
        "rule", "rules", "policy", "policies", "limit", "limits", "maximum",
        "how to borrow", "how do i borrow", "borrow a book", "how to return",
        "return a book", "fine rule", "fine rules", "fine rate", "overdue rule",
        "loan period", "how long", "use the library", "library system",
    }
    is_personal_due_query = any(w in tokens for w in ("my", "i", "me")) and any(
        w in tokens for w in ("borrowed", "loans", "loan", "due", "overdue", "currently", "history")
    )
    if (
        any(phrase in low for phrase in rules_keywords)
        or (any(w in tokens for w in ("rule", "rules", "policy", "policies", "limit", "limits", "return")) and not is_personal_due_query)
        or ("how" in tokens and "borrow" in tokens)
    ):
        rules = LibraryRule.get_active_rules()
        history = get_student_borrowing_history(student)
        active_count = len(history["current_loans"])
        fines = get_student_fines_summary(student)
        default_reply = (
            f"According to current library settings: each student may borrow up to "
            f"{rules.max_books_per_student} book(s) at a time (you currently have {active_count} active loan(s)). "
            f"The standard loan duration is {rules.default_borrow_days} day(s), and overdue books incur a fine "
            f"of {rules.fine_rate_decimal:.2f} per day after the due date. To borrow or return a book, visit the "
            f"library circulation desk where a librarian or administrator issues and verifies returns against your "
            f"Student ID ({student.display_student_id}). You can track due dates, returns, and fines "
            f"(your unpaid balance: {fines['outstanding_total']}) inside the Student Portal."
        )
        reply, mode = _maybe_polish_with_llm(question, default_reply, default_reply)
        return {
            "reply": reply,
            "intent": "library_rules",
            "source_mode": mode,
            "books": [],
            "timestamp": datetime.now(timezone.utc).strftime("%H:%M UTC"),
        }

    # 5. Personalized student borrowing status, due dates, overdue & history
    if (
        any(w in tokens for w in ("my", "i", "me"))
        and any(w in tokens for w in ("borrowed", "borrowing", "loan", "loans", "due", "overdue", "history", "returned", "reading"))
        and not any(w in tokens for w in ("recommend", "similar", "suggest"))
    ):
        history = get_student_borrowing_history(student)
        insights = get_student_reading_insights(student)
        current = history["current_loans"]

        if any(w in tokens for w in ("overdue", "late")):
            overdue_loans = [c for c in current if c["status"] == "OVERDUE"]
            if overdue_loans:
                items_txt = "; ".join(
                    f"{c['book_title']} (due {c['due_date']}, {c['overdue_days']} day(s) overdue, fine {c['unpaid_fine']})"
                    for c in overdue_loans
                )
                default_reply = f"You have {len(overdue_loans)} overdue book(s): {items_txt}."
            else:
                default_reply = "You have no overdue books right now."
        elif "history" in tokens or "returned" in tokens or "insights" in tokens:
            summary = insights["summary"]
            top_cat = summary["most_read_category"]["name"] if summary["most_read_category"] else "None yet"
            default_reply = (
                f"Your verified borrowing summary: {summary['total_borrowed']} total book(s) borrowed, "
                f"{summary['currently_borrowed']} currently active, and {summary['total_returned']} returned. "
                f"Your most-read category is {top_cat}."
            )
            if current:
                active_txt = "; ".join(f"{c['book_title']} (due {c['due_date']})" for c in current[:4])
                default_reply += f" Active loan(s): {active_txt}."
        else:
            if current:
                active_txt = "; ".join(
                    f"{c['book_title']} (due {c['due_date']}, status: {c['status']})"
                    for c in current[:5]
                )
                default_reply = f"You currently have {len(current)} borrowed book(s): {active_txt}."
            else:
                default_reply = (
                    f"You have no currently borrowed books (total past loans: {history['total_count']})."
                )

        reply, mode = _maybe_polish_with_llm(question, default_reply, default_reply)
        return {
            "reply": reply,
            "intent": "student_borrowing_status",
            "source_mode": mode,
            "books": [],
            "timestamp": datetime.now(timezone.utc).strftime("%H:%M UTC"),
        }

    # 6. Personalized Recommendations based on borrowing history
    if any(phrase in low for phrase in (
        "similar to", "i borrowed", "my history", "based on my", "recommend for me", "for me", "what should i read",
    )) or (("recommend" in tokens or "suggest" in tokens) and "my" in tokens):
        rec_data = get_recommendations_for_student(student, limit=5)
        recs = rec_data.get("recommendations", [])
        if recs:
            cards = [_serialize_rec_card(r) for r in recs]
            intro = (
                "Based on your borrowing history and reading profile, here are available recommendations from the catalog:"
                if rec_data.get("has_history")
                else "You don't have borrowing history yet, so here are popular available picks matched to your profile:"
            )
            titles_fact = ", ".join(f"{c['title']} by {c['author']} ({c['available_copies']} available)" for c in cards)
            reply, mode = _maybe_polish_with_llm(question, f"{intro} {titles_fact}", intro)
            return {
                "reply": reply,
                "intent": "personalized_recommendations",
                "source_mode": mode,
                "books": cards,
                "timestamp": datetime.now(timezone.utc).strftime("%H:%M UTC"),
            }
        return {
            "reply": "There are currently no available recommendation matches in the library catalog.",
            "intent": "personalized_recommendations",
            "source_mode": "database_nlp",
            "books": [],
            "timestamp": datetime.now(timezone.utc).strftime("%H:%M UTC"),
        }

    # 7. Availability queries ("Which books are available?", "Is X available?", "How many copies of X?")
    if any(w in tokens for w in ("available", "availability", "copies", "copy", "stock")):
        subject = sanitize_search_query(AVAILABILITY_PREFIX_RE.sub(" ", question))
        if not subject or len(subject) < 2 or "which books" in low or "currently available" in low:
            avail_books = (
                Book.query.options(joinedload(Book.category))
                .filter(Book.available_copies > 0)
                .order_by(Book.available_copies.desc(), Book.title.asc())
                .limit(5)
                .all()
            )
            total_avail_titles = Book.query.filter(Book.available_copies > 0).count()
            if avail_books:
                cards = [_serialize_book_card(b) for b in avail_books]
                default_reply = (
                    f"There are currently {total_avail_titles} title(s) with copies available in the library. "
                    f"Here are the top available books:"
                )
                fact = default_reply + " " + ", ".join(
                    f"{c['title']} ({c['available_copies']}/{c['total_copies']} copies)" for c in cards
                )
                reply, mode = _maybe_polish_with_llm(question, fact, default_reply)
                return {
                    "reply": reply,
                    "intent": "catalog_availability",
                    "source_mode": mode,
                    "books": cards,
                    "timestamp": datetime.now(timezone.utc).strftime("%H:%M UTC"),
                }
            return {
                "reply": "There are currently no available books in the library catalog.",
                "intent": "catalog_availability",
                "source_mode": "database_nlp",
                "books": [],
                "timestamp": datetime.now(timezone.utc).strftime("%H:%M UTC"),
            }

        # Specific book availability lookup via Smart Search
        search_res = smart_search_books(search=subject, per_page=5, paginate=True)
        matches = search_res["books"]
        if matches:
            cards = [_serialize_book_card(b) for b in matches]
            top = cards[0]
            default_reply = (
                f"\"{top['title']}\" by {top['author']} is currently "
                f"{'Available' if top['is_available'] else 'Unavailable'} "
                f"({top['available_copies']} of {top['total_copies']} copies available)."
            )
            reply, mode = _maybe_polish_with_llm(question, default_reply, default_reply)
            return {
                "reply": reply,
                "intent": "book_availability_check",
                "source_mode": mode,
                "books": cards,
                "timestamp": datetime.now(timezone.utc).strftime("%H:%M UTC"),
            }
        return {
            "reply": f"I could not verify availability for \"{subject}\" because no matching book was found in the library catalog.",
            "intent": "book_availability_check",
            "source_mode": "database_nlp",
            "books": [],
            "timestamp": datetime.now(timezone.utc).strftime("%H:%M UTC"),
        }

    # 8. Natural-Language Book Discovery via Phase 9.2 Smart Book Search
    search_res = smart_search_books(search=question, per_page=5, paginate=True)
    matched_books = search_res["books"]
    has_discovery_signal = bool(tokens & DISCOVERY_INTENT_WORDS) or bool(matched_books)

    if matched_books:
        # Prefer showing available titles prominently while keeping real availability metadata intact
        ordered = sorted(matched_books, key=lambda b: (-int(b.is_available),))
        cards = [_serialize_book_card(b) for b in ordered]
        available_count = sum(1 for c in cards if c["is_available"])
        default_reply = (
            f"I found {search_res['total']} matching book(s) in our catalog "
            f"({available_count} of the top {len(cards)} shown currently available):"
        )
        if search_res.get("spelling_corrections"):
            corr = ", ".join(f"'{k}' -> '{v}'" for k, v in search_res["spelling_corrections"].items())
            default_reply += f" (Matched with spelling check: {corr}.)"
        fact = default_reply + " " + ", ".join(
            f"{c['title']} by {c['author']} ({c['status_label']}: {c['available_copies']}/{c['total_copies']})"
            for c in cards
        )
        reply, mode = _maybe_polish_with_llm(question, fact, default_reply)
        return {
            "reply": reply,
            "intent": "book_discovery",
            "source_mode": mode,
            "books": cards,
            "timestamp": datetime.now(timezone.utc).strftime("%H:%M UTC"),
        }

    # 9. Graceful fallback for unverified / out-of-scope questions
    if has_discovery_signal and tokens & {"suggest", "recommend", "find", "show", "book", "books"}:
        reply = (
            "I couldn't find any books in the library catalog matching that topic right now, "
            "and I can only suggest verified books stored in our database. Try another keyword, author, or browse the catalog."
        )
    else:
        reply = (
            "I cannot verify that information from the library database. I can help you search the book catalog, "
            "check live copy availability, explain borrowing and fine rules, or review your personal loans and fines."
        )
    return {
        "reply": reply,
        "intent": "unknown_unverified",
        "source_mode": "database_nlp",
        "books": [],
        "timestamp": datetime.now(timezone.utc).strftime("%H:%M UTC"),
    }
