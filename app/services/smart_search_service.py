"""
AI Smart Book Search Service (Phase 9.2).

Implements lightweight, deterministic Information Retrieval & NLP search over the
existing `books` and `categories` SQLAlchemy models:
- Natural-language query parsing (stopword & conversational intent removal)
- Multi-field weighted matching (ISBN, exact/partial title, author, category, description)
- Domain synonym & related-concept expansion
- Typo/spelling-mistake tolerance via normalized edit similarity (alphabetic tokens >= 4 chars)
- Case-insensitive matching and strict relevance ordering (most relevant results first)
- Autocomplete suggestions derived directly from real catalog records
"""

from collections import Counter
from difflib import SequenceMatcher
import math
import re
from typing import Any, Optional

from sqlalchemy.orm import joinedload

from app import db
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.category import Category


MAX_QUERY_LENGTH = 200
TOKEN_RE = re.compile(r"[a-z0-9]+")


class SmartPagination:
    """Pagination adapter matching Flask-SQLAlchemy Pagination interface for templates."""

    def __init__(self, items: list[Any], page: int, per_page: int, total: int):
        self.items = items
        self.page = page
        self.per_page = per_page
        self.total = total
        self.pages = max(1, math.ceil(total / per_page)) if total > 0 else 1
        self.has_prev = page > 1
        self.has_next = page < self.pages
        self.prev_num = page - 1
        self.next_num = page + 1

    def iter_pages(
        self,
        left_edge: int = 1,
        right_edge: int = 1,
        left_current: int = 1,
        right_current: int = 2,
    ):
        last = 0
        for num in range(1, self.pages + 1):
            in_window = (
                num <= left_edge
                or (self.page - left_current - 1 < num < self.page + right_current)
                or num > self.pages - right_edge
            )
            if in_window:
                if last + 1 != num:
                    yield None
                yield num
                last = num

# Conversational / intent words stripped from natural-language searches
NL_STOPWORDS = frozenset({
    "a", "about", "all", "an", "and", "any", "are", "as", "at", "be", "beginner",
    "beginners", "best", "book", "books", "by", "can", "could", "do", "edition",
    "find", "for", "from", "get", "give", "good", "guide", "handbook", "have",
    "help", "how", "i", "in", "into", "is", "it", "learn", "learning", "looking",
    "me", "more", "most", "my", "need", "of", "on", "or", "particular", "please",
    "recommend", "related", "search", "show", "some", "start", "starting",
    "suggest", "that", "the", "this", "to", "topic", "understand", "want", "what",
    "which", "who", "with", "would", "written", "you",
})

# Domain synonym & related-concept clusters (keep concise and non-fabricated)
SYNONYM_GROUPS: list[set[str]] = [
    {"ai", "artificial", "intelligence", "neural", "networks", "cognitive", "deep", "machine", "learning"},
    {"ml", "machine", "learning", "neural", "statistics", "scikit", "predictive", "analytics"},
    {"python", "py", "programming", "coding", "scripting", "software", "developer"},
    {"dsa", "data", "structures", "algorithms", "algorithm", "trees", "graphs", "sorting", "complexity"},
    {"db", "dbms", "database", "databases", "sql", "mysql", "postgresql", "relational", "nosql"},
    {"web", "html", "css", "javascript", "js", "flask", "django", "frontend", "backend", "api"},
    {"security", "cybersecurity", "cryptography", "crypto", "encryption", "infosec", "privacy"},
    {"os", "operating", "system", "systems", "kernel", "concurrency", "threads", "linux"},
    {"math", "mathematics", "calculus", "algebra", "linear", "geometry", "probability", "statistics"},
    {"motivational", "motivation", "inspiration", "inspirational", "self", "habits", "mindset", "growth", "success", "leadership", "productivity"},
    {"fiction", "novel", "novels", "literature", "classics", "classic", "story", "stories"},
    {"physics", "quantum", "mechanics", "optics", "relativity", "thermodynamics"},
    {"history", "historical", "civilization", "civilizations", "ancient", "empire", "world"},
    {"business", "management", "finance", "economics", "startup", "entrepreneurship", "marketing"},
]

SYNONYM_MAP: dict[str, set[str]] = {}
for _group in SYNONYM_GROUPS:
    for _term in _group:
        SYNONYM_MAP.setdefault(_term, set()).update(_group - {_term})


def _simple_stem(word: str) -> str:
    """Lightweight suffix normalization so plurals/gerunds match cleanly."""
    if len(word) <= 3 or any(ch.isdigit() for ch in word):
        return word
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("ing") and len(word) > 5:
        return word[:-3]
    if word.endswith("es") and len(word) > 4 and not word.endswith(("ss", "us")):
        return word[:-2]
    if word.endswith("s") and len(word) > 3 and not word.endswith("ss"):
        return word[:-1]
    return word


def sanitize_search_query(raw_query: Optional[str]) -> str:
    """Normalize whitespace and enforce maximum safe query length."""
    if not raw_query:
        return ""
    cleaned = " ".join(str(raw_query).strip().split())
    return cleaned[:MAX_QUERY_LENGTH]


def extract_query_terms(cleaned_query: str) -> tuple[list[str], list[str]]:
    """
    Parse natural-language search text into:
    - `primary_terms`: meaningful non-stopword tokens
    - `all_tokens`: raw alphanumeric tokens (used for exact phrase/author fallback)
    """
    raw_tokens = TOKEN_RE.findall(cleaned_query.lower())
    primary = [
        tok for tok in raw_tokens
        if tok not in NL_STOPWORDS or any(ch.isdigit() for ch in tok)
    ]
    # Keep "learning" if paired with "machine" or "deep" ("machine learning" / "deep learning")
    if "machine" in raw_tokens and "learning" in raw_tokens and "learning" not in primary:
        primary.append("learning")
    if "deep" in raw_tokens and "learning" in raw_tokens and "learning" not in primary:
        primary.append("learning")

    if not primary:
        primary = [tok for tok in raw_tokens if len(tok) >= 2]

    # Deduplicate preserving order
    seen: set[str] = set()
    ordered_primary = []
    for tok in primary:
        if tok not in seen:
            seen.add(tok)
            ordered_primary.append(tok)

    return ordered_primary, raw_tokens


def _book_field_tokens(book: Book) -> dict[str, set[str]]:
    """Build normalized + stemmed token sets per searchable book field."""
    cat_name = book.category.name if book.category else ""
    fields = {
        "title": TOKEN_RE.findall((book.title or "").lower()),
        "author": TOKEN_RE.findall((book.author or "").lower()),
        "category": TOKEN_RE.findall(cat_name.lower()),
        "description": TOKEN_RE.findall((book.description or "").lower()),
        "publisher": TOKEN_RE.findall((book.publisher or "").lower()),
    }
    return {
        k: set(toks) | {_simple_stem(t) for t in toks}
        for k, toks in fields.items()
    }


def _find_best_fuzzy_token(query_tok: str, catalog_vocab: set[str]) -> Optional[tuple[str, float]]:
    """
    Find closest spelling match in catalog vocabulary for alphabetic tokens >= 4 chars.
    Never fuzzes digits/ISBNs.
    """
    if len(query_tok) < 4 or not query_tok.isalpha():
        return None
    best_tok: Optional[str] = None
    best_ratio = 0.0
    for vocab_tok in catalog_vocab:
        if len(vocab_tok) < 4 or not vocab_tok.isalpha():
            continue
        if abs(len(vocab_tok) - len(query_tok)) > 2:
            continue
        ratio = SequenceMatcher(None, query_tok, vocab_tok).ratio()
        if ratio >= 0.78 and ratio > best_ratio:
            best_ratio = ratio
            best_tok = vocab_tok
    if best_tok:
        return best_tok, best_ratio
    return None


def _sort_book_list(books: list[Book], sort_by: str, borrow_counts: dict[int, int]) -> list[Book]:
    """Sort matching Book objects deterministically according to allowed `sort_by` key."""
    key = (sort_by or "relevance").strip().lower()
    if key == "title_asc":
        return sorted(books, key=lambda b: (b.title.lower(), -b.id))
    if key == "title_desc":
        return sorted(books, key=lambda b: b.title.lower(), reverse=True)
    if key == "author_asc":
        return sorted(books, key=lambda b: (b.author.lower(), b.title.lower()))
    if key == "author_desc":
        return sorted(books, key=lambda b: (b.author.lower(), b.title.lower()), reverse=True)
    if key == "popularity_desc":
        return sorted(books, key=lambda b: (-borrow_counts.get(b.id, 0), -int(b.available_copies or 0), b.title.lower()))
    if key == "popularity_asc":
        return sorted(books, key=lambda b: (borrow_counts.get(b.id, 0), b.title.lower()))
    if key == "availability_desc":
        return sorted(books, key=lambda b: (-int(b.available_copies or 0), b.title.lower()))
    if key == "availability_asc":
        return sorted(books, key=lambda b: (int(b.available_copies or 0), b.title.lower()))
    if key == "year_desc":
        return sorted(books, key=lambda b: (-int(b.publication_year or 0), b.title.lower()))
    if key == "year_asc":
        return sorted(books, key=lambda b: (int(b.publication_year or 0), b.title.lower()))
    return books


def _book_borrow_counts() -> dict[int, int]:
    """Fetch real lifetime borrow counts per book ID for popularity sorting."""
    rows = (
        db.session.query(BookIssue.book_id, db.func.count(BookIssue.id))
        .group_by(BookIssue.book_id)
        .all()
    )
    return {int(bid): int(cnt or 0) for bid, cnt in rows}


def get_popular_catalog_categories(limit: int = 5) -> list[dict[str, Any]]:
    """Return real popular catalog categories derived from borrowing history or catalog count."""
    rows = (
        db.session.query(Category.name, db.func.count(BookIssue.id).label("borrows"))
        .join(Book, Book.category_id == Category.id)
        .outerjoin(BookIssue, BookIssue.book_id == Book.id)
        .group_by(Category.id, Category.name)
        .order_by(db.desc("borrows"), Category.name.asc())
        .limit(max(1, min(10, int(limit or 5))))
        .all()
    )
    return [{"name": name, "borrows": int(borrows or 0)} for name, borrows in rows]


def smart_search_books(
    search: str = "",
    category_id: Optional[int] = None,
    availability: str = "",
    year_from: Optional[int] = None,
    year_to: Optional[int] = None,
    sort_by: str = "relevance",
    page: int = 1,
    per_page: int = 12,
    paginate: bool = True,
) -> dict[str, Any]:
    """
    Execute ranked NLP Smart Book Search using real database records with multi-filter
    (category, availability, publication year range), sorting, and safe pagination.
    """
    cleaned_query = sanitize_search_query(search)
    cleaned_avail = (availability or "").strip().lower()
    cleaned_sort = (sort_by or "relevance").strip().lower()
    safe_per_page = min(max(1, int(per_page or 12)), 48)

    # Parameterized SQLAlchemy base query
    query = Book.query.join(Category, Book.category_id == Category.id).options(joinedload(Book.category))
    if category_id and category_id > 0:
        query = query.filter(Book.category_id == category_id)
    if cleaned_avail in ("available", "avail"):
        query = query.filter(Book.available_copies > 0)
    elif cleaned_avail in ("unavailable", "out_of_stock"):
        query = query.filter(Book.available_copies <= 0)
    if year_from and year_from > 0:
        query = query.filter(Book.publication_year >= int(year_from))
    if year_to and year_to > 0:
        query = query.filter(Book.publication_year <= int(year_to))

    filtered_books = query.order_by(Book.title.asc(), Book.id.desc()).all()
    borrow_counts = _book_borrow_counts() if cleaned_sort in ("popularity_desc", "popularity_asc") else {}

    if not cleaned_query:
        if cleaned_sort != "relevance":
            filtered_books = _sort_book_list(filtered_books, cleaned_sort, borrow_counts)
        total = len(filtered_books)
        pages = max(1, math.ceil(total / safe_per_page)) if paginate and total > 0 else 1
        current_page = min(max(1, page), pages) if paginate else 1
        sliced = (
            filtered_books[(current_page - 1) * safe_per_page : current_page * safe_per_page]
            if paginate
            else filtered_books
        )
        return {
            "books": sliced,
            "pagination": SmartPagination(sliced, current_page, safe_per_page, total),
            "total": total,
            "page": current_page,
            "pages": pages,
            "has_prev": current_page > 1,
            "has_next": current_page < pages,
            "prev_num": current_page - 1,
            "next_num": current_page + 1,
            "query": "",
            "extracted_terms": [],
            "spelling_corrections": {},
            "synonyms_used": [],
            "match_reasons": {},
            "sort_by": cleaned_sort,
            "per_page": safe_per_page,
        }

    primary_terms, _raw_tokens = extract_query_terms(cleaned_query)
    lowered_query = cleaned_query.lower()
    isbn_query = re.sub(r"[^a-z0-9]", "", lowered_query)

    # Precompute field tokens and catalog alphabetic vocabulary for typo tolerance
    book_token_map: dict[int, dict[str, set[str]]] = {}
    catalog_vocab: set[str] = set()
    df_counter: Counter[str] = Counter()

    for b in filtered_books:
        ftoks = _book_field_tokens(b)
        book_token_map[b.id] = ftoks
        union_toks = set().union(*ftoks.values())
        catalog_vocab.update(union_toks)
        df_counter.update(union_toks)

    total_docs = max(1, len(filtered_books))
    idf = {
        term: math.log((1.0 + total_docs) / (1.0 + freq)) + 1.0
        for term, freq in df_counter.items()
    }

    # Resolve spelling corrections and deduplicated synonym expansions once per query
    # Mapping: token -> (best_weight, reason_tag); primary matches strictly outrank synonyms
    spelling_corrections: dict[str, str] = {}
    synonyms_used: set[str] = set()
    term_weights: dict[str, tuple[float, Optional[str]]] = {}
    primary_phrase = " ".join(primary_terms)

    def _register_term(tok: str, weight: float, tag: Optional[str]) -> None:
        existing = term_weights.get(tok)
        if existing is None or weight > existing[0]:
            term_weights[tok] = (weight, tag)

    for term in primary_terms:
        stemmed = _simple_stem(term)
        _register_term(term, 1.0, None)
        if stemmed != term:
            _register_term(stemmed, 0.95, None)

        # Typo tolerance only when exact/stemmed term isn't already in catalog vocabulary
        if term not in catalog_vocab and stemmed not in catalog_vocab:
            fuzzy = _find_best_fuzzy_token(term, catalog_vocab)
            if fuzzy:
                corrected_tok, ratio = fuzzy
                spelling_corrections[term] = corrected_tok
                _register_term(corrected_tok, 0.72 * ratio, f"corrected '{term}' -> '{corrected_tok}'")

        # Synonyms & related keywords (secondary weight, never duplicated across primary tokens)
        syns = set(SYNONYM_MAP.get(term, set())) | set(SYNONYM_MAP.get(stemmed, set()))
        for syn in syns:
            if syn not in term_weights:
                synonyms_used.add(syn)
            _register_term(syn, 0.28, f"related to '{term}'")

    effective_terms = [(tok, w, tag) for tok, (w, tag) in term_weights.items()]
    primary_set = set(primary_terms)

    scored_results: list[tuple[float, Book, str]] = []

    for book in filtered_books:
        title_low = (book.title or "").lower()
        author_low = (book.author or "").lower()
        cat_low = (book.category.name if book.category else "").lower()
        desc_low = (book.description or "").lower()
        isbn_clean = re.sub(r"[^a-z0-9]", "", (book.isbn or "").lower())
        ftoks = book_token_map[book.id]

        score = 0.0
        reasons: list[str] = []

        # 1. ISBN exact or partial numeric match
        if len(isbn_query) >= 4 and any(ch.isdigit() for ch in isbn_query):
            if isbn_query == isbn_clean:
                score += 150.0
                reasons.append("Exact ISBN match")
            elif isbn_query in isbn_clean:
                score += 110.0
                reasons.append("ISBN match")

        # 2. Exact & Partial Title match (including extracted natural-language phrase)
        if lowered_query == title_low:
            score += 130.0
            reasons.append("Exact title match")
        elif len(lowered_query) >= 3 and lowered_query in title_low:
            score += 60.0
            reasons.append("Title match")
        elif len(primary_terms) >= 2 and primary_phrase in title_low:
            score += 42.0
            reasons.append("Title match")

        # 3. Exact & Partial Author match
        if lowered_query == author_low:
            score += 95.0
            reasons.append("Author match")
        elif len(lowered_query) >= 3 and lowered_query in author_low:
            score += 50.0
            reasons.append("Author match")
        elif len(primary_terms) >= 2 and primary_phrase in author_low:
            score += 36.0
            reasons.append("Author match")

        # 4. Exact & Partial Category match
        if lowered_query == cat_low or (len(lowered_query) >= 3 and lowered_query in cat_low):
            score += 45.0
            reasons.append("Category match")
        elif len(primary_terms) >= 2 and primary_phrase in cat_low:
            score += 24.0
            reasons.append("Category match")

        # 5. Token-weighted TF-IDF / NL keyword / synonym / fuzzy matching
        matched_primary_hits = 0
        for tok, weight, tag in effective_terms:
            tok_idf = idf.get(tok, 1.0)
            hit = False
            if tok in ftoks["title"] or (len(tok) >= 3 and tok in title_low):
                score += 14.0 * weight * tok_idf
                hit = True
                if not tag and "Title match" not in reasons and "Title keyword match" not in reasons:
                    reasons.append("Title keyword match")
            if tok in ftoks["author"] or (len(tok) >= 3 and tok in author_low):
                score += 12.0 * weight * tok_idf
                hit = True
                if not tag and "Author match" not in reasons:
                    reasons.append("Author match")
            if tok in ftoks["category"] or (len(tok) >= 3 and tok in cat_low):
                score += 11.0 * weight * tok_idf
                hit = True
                if not tag and "Category match" not in reasons:
                    reasons.append("Category match")
            if tok in ftoks["description"] or (len(tok) >= 4 and tok in desc_low):
                score += 6.0 * weight * tok_idf
                hit = True
                if not tag and "Description match" not in reasons:
                    reasons.append("Description match")

            if hit and tag is None and tok in primary_set:
                matched_primary_hits += 1
            elif hit and tag and tag.capitalize() not in reasons:
                reasons.append(tag.capitalize())

        # Multi-term coverage bonus when a natural-language query matches multiple keywords
        if len(primary_terms) >= 2 and matched_primary_hits >= 2:
            score += 10.0 * matched_primary_hits

        if score > 0.0:
            scored_results.append((score, book, " · ".join(reasons[:2]) if reasons else "Keyword match"))

    # Strict relevance ranking: highest score first, available copies favored on ties
    scored_results.sort(key=lambda entry: (-round(entry[0], 4), -int(entry[1].is_available), entry[1].title.lower()))

    ordered_books = [entry[1] for entry in scored_results]
    if cleaned_sort != "relevance":
        ordered_books = _sort_book_list(ordered_books, cleaned_sort, borrow_counts)
    match_reasons = {entry[1].id: entry[2] for entry in scored_results}

    total = len(ordered_books)
    pages = max(1, math.ceil(total / safe_per_page)) if paginate and total > 0 else 1
    current_page = min(max(1, page), pages) if paginate else 1
    sliced = (
        ordered_books[(current_page - 1) * safe_per_page : current_page * safe_per_page]
        if paginate
        else ordered_books
    )

    return {
        "books": sliced,
        "pagination": SmartPagination(sliced, current_page, safe_per_page, total),
        "total": total,
        "page": current_page,
        "pages": pages,
        "has_prev": current_page > 1,
        "has_next": current_page < pages,
        "prev_num": current_page - 1,
        "next_num": current_page + 1,
        "query": cleaned_query,
        "extracted_terms": primary_terms,
        "spelling_corrections": spelling_corrections,
        "synonyms_used": sorted(synonyms_used)[:6],
        "match_reasons": match_reasons,
        "sort_by": cleaned_sort,
        "per_page": safe_per_page,
    }


def get_search_suggestions(
    prefix: str = "",
    limit: int = 8,
    category_id: Optional[int] = None,
    availability: str = "",
) -> list[dict[str, str]]:
    """
    Generate real autocomplete suggestions from catalog book titles, authors, and categories.
    Respects active category and availability filters when provided.
    """
    cleaned = sanitize_search_query(prefix).lower()
    cleaned_avail = (availability or "").strip().lower()
    suggestions: list[dict[str, str]] = []
    seen_labels: set[str] = set()

    book_query = Book.query
    if category_id and category_id > 0:
        book_query = book_query.filter(Book.category_id == category_id)
    if cleaned_avail in ("available", "avail"):
        book_query = book_query.filter(Book.available_copies > 0)
    elif cleaned_avail in ("unavailable", "out_of_stock"):
        book_query = book_query.filter(Book.available_copies <= 0)

    cat_query = Category.query
    if category_id and category_id > 0:
        cat_query = cat_query.filter(Category.id == category_id)

    if not cleaned:
        # Provide matching category & book title suggestions directly from the database
        cats = cat_query.order_by(Category.name.asc()).limit(4).all()
        for c in cats:
            if c.name.lower() not in seen_labels:
                seen_labels.add(c.name.lower())
                suggestions.append({"text": c.name, "type": "Category"})
        books = book_query.order_by(Book.available_copies.desc(), Book.title.asc()).limit(4).all()
        for b in books:
            if b.title.lower() not in seen_labels:
                seen_labels.add(b.title.lower())
                suggestions.append({"text": b.title, "type": "Book"})
        return suggestions[:limit]

    pattern = f"%{cleaned}%"
    matched_books = (
        book_query.filter(Book.title.ilike(pattern))
        .order_by(Book.title.asc())
        .limit(limit)
        .all()
    )
    for b in matched_books:
        if b.title.lower() not in seen_labels:
            seen_labels.add(b.title.lower())
            suggestions.append({"text": b.title, "type": "Book"})

    matched_authors = (
        book_query.filter(Book.author.ilike(pattern))
        .order_by(Book.author.asc())
        .limit(limit)
        .all()
    )
    for b in matched_authors:
        if b.author.lower() not in seen_labels:
            seen_labels.add(b.author.lower())
            suggestions.append({"text": b.author, "type": "Author"})

    matched_cats = (
        cat_query.filter(Category.name.ilike(pattern))
        .order_by(Category.name.asc())
        .limit(limit)
        .all()
    )
    for c in matched_cats:
        if c.name.lower() not in seen_labels:
            seen_labels.add(c.name.lower())
            suggestions.append({"text": c.name, "type": "Category"})

    return suggestions[:limit]
