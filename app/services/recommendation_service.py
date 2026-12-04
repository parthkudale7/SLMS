"""
AI-Powered Book Recommendation Engine (Phase 9.1).

Implements a hybrid recommendation pipeline without heavy external dependencies:
1. Content-Based Filtering:
   - Weighted TF-IDF feature vectors across book category, title, author, and description.
   - Cosine similarity between candidate catalog books and the student's borrowed history.
   - Student borrowing category affinity (most frequently borrowed categories).
   - Explicit student reading interests (`student.reading_interests`) & `student.department`.
2. Collaborative Filtering:
   - Peer user-item Jaccard similarity when sufficient overlapping borrowing history exists.
   - Surfaces books frequently borrowed by peers with similar reading profiles.
3. Cold-Start & Popularity Fallback:
   - When a student has no borrowing history or collaborative signal is sparse,
     ranks available catalog titles by department/interest relevance and library-wide popularity.
4. Privacy & Availability Guarantees:
   - Only uses anonymized `(student_id, book_id)` co-occurrence pairs internally.
   - Never recommends unavailable (`available_copies <= 0`) books as immediately borrowable.
   - Never exposes other students' identities or private borrowing records.
"""

from collections import Counter, defaultdict
import math
import re
from typing import Any, Optional

from sqlalchemy import func
from sqlalchemy.orm import joinedload

from app import db
from app.models.book import Book
from app.models.book_issue import BookIssue
from app.models.student import Student


STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "edition", "for", "from",
    "guide", "handbook", "in", "into", "introduction", "is", "it", "of", "on",
    "or", "principles", "second", "the", "third", "to", "volume", "with",
})

TOKEN_RE = re.compile(r"[a-z0-9]{2,}")


def _tokenize(text: Optional[str]) -> list[str]:
    """Extract normalized alphanumeric tokens excluding common stopwords."""
    if not text:
        return []
    return [tok for tok in TOKEN_RE.findall(text.lower()) if tok not in STOPWORDS]


def _book_weighted_tokens(book: Book) -> list[str]:
    """Build weighted feature tokens representing a book's semantic profile."""
    cat_name = book.category.name if book.category else ""
    tokens: list[str] = []
    tokens.extend(_tokenize(cat_name) * 3)
    tokens.extend(_tokenize(book.title) * 3)
    tokens.extend(_tokenize(book.author) * 2)
    tokens.extend(_tokenize(book.description))
    return tokens


def _build_tfidf_space(books: list[Book]) -> tuple[dict[int, dict[str, float]], dict[str, float]]:
    """
    Compute normalized TF-IDF vectors for all catalog books and return
    `(book_vectors, idf_weights)`.
    """
    doc_tokens: dict[int, list[str]] = {}
    df: Counter[str] = Counter()

    for book in books:
        toks = _book_weighted_tokens(book)
        doc_tokens[book.id] = toks
        df.update(set(toks))

    total_docs = max(1, len(books))
    idf: dict[str, float] = {
        term: math.log((1.0 + total_docs) / (1.0 + freq)) + 1.0
        for term, freq in df.items()
    }

    vectors: dict[int, dict[str, float]] = {}
    for book_id, toks in doc_tokens.items():
        vectors[book_id] = _vectorize_tokens(toks, idf)

    return vectors, idf


def _vectorize_tokens(tokens: list[str], idf: dict[str, float]) -> dict[str, float]:
    """Convert raw token list into an L2-normalized TF-IDF vector dict."""
    if not tokens:
        return {}
    tf = Counter(tokens)
    total = float(len(tokens))
    vec: dict[str, float] = {}
    norm_sq = 0.0
    for term, count in tf.items():
        weight = (count / total) * idf.get(term, 1.0)
        if weight > 0.0:
            vec[term] = weight
            norm_sq += weight * weight
    if norm_sq <= 0.0:
        return {}
    inv_norm = 1.0 / math.sqrt(norm_sq)
    return {term: val * inv_norm for term, val in vec.items()}


def _cosine_sim(vec_a: dict[str, float], vec_b: dict[str, float]) -> float:
    """Compute dot-product cosine similarity between two normalized sparse vectors."""
    if not vec_a or not vec_b:
        return 0.0
    if len(vec_a) > len(vec_b):
        vec_a, vec_b = vec_b, vec_a
    return sum(val * vec_b.get(term, 0.0) for term, val in vec_a.items())


def _merge_centroid(vectors: list[dict[str, float]]) -> dict[str, float]:
    """Compute an L2-normalized centroid across multiple normalized sparse vectors."""
    if not vectors:
        return {}
    accum: defaultdict[str, float] = defaultdict(float)
    for vec in vectors:
        for term, val in vec.items():
            accum[term] += val
    norm_sq = sum(v * v for v in accum.values())
    if norm_sq <= 0.0:
        return {}
    inv_norm = 1.0 / math.sqrt(norm_sq)
    return {term: val * inv_norm for term, val in accum.items()}


def _select_reason(
    is_cold_start: bool,
    collab_score: float,
    category_score: float,
    related_cat_score: float,
    content_score: float,
    interest_score: float,
    popularity_score: float,
    category_name: str,
    related_from_cat: Optional[str],
    best_match_title: Optional[str],
) -> tuple[str, str]:
    """Produce a clear, human-readable recommendation reason and strategy label."""
    if not is_cold_start:
        if collab_score >= 0.20 and collab_score >= category_score and collab_score >= content_score:
            return (
                "Popular among students with similar reading preferences",
                "Collaborative Filtering",
            )
        if category_score > 0.0 and category_score >= content_score:
            return (
                f"Because you frequently borrow books in {category_name}",
                "Category Affinity",
            )
        if related_cat_score >= 0.25 and related_from_cat and related_cat_score >= content_score:
            return (
                f"Related category to your {related_from_cat} reading",
                "Related Category",
            )
        if content_score >= 0.08 and best_match_title:
            return (
                f"Similar to '{best_match_title}' that you borrowed",
                "Content Similarity",
            )
        if interest_score > 0.05:
            return (
                "Matches your selected reading interests and department",
                "Interest Match",
            )
        if popularity_score > 0.0:
            return (
                "Popular among other readers in the library",
                "Popular Pick",
            )

    if interest_score > 0.05:
        return (
            "Aligned with your department & reading interests",
            "Interest Match",
        )
    if popularity_score > 0.0:
        return (
            "Popular available book among library students",
            "Popular Pick",
        )
    return (
        f"Available now in {category_name}",
        "Catalog Discovery",
    )


def get_recommendations_for_student(
    student: Student,
    limit: int = 6,
) -> dict[str, Any]:
    """
    Generate personalized, availability-checked book recommendations for `student`.

    Returns:
        {
            "recommendations": [...],
            "mode": "hybrid" | "cold_start" | "empty",
            "has_history": bool,
            "unavailable_excluded_count": int,
            "available_catalog_count": int,
        }
    """
    all_books = (
        Book.query.options(joinedload(Book.category))
        .order_by(Book.created_at.desc(), Book.id.desc())
        .all()
    )
    if not all_books:
        return {
            "recommendations": [],
            "mode": "empty",
            "has_history": False,
            "unavailable_excluded_count": 0,
            "available_catalog_count": 0,
        }

    books_by_id = {b.id: b for b in all_books}

    # Fetch anonymized (student_id, book_id) borrowing records
    issue_pairs = db.session.query(BookIssue.student_id, BookIssue.book_id).all()
    global_borrow_counts: Counter[int] = Counter()
    peer_book_sets: defaultdict[int, set[int]] = defaultdict(set)
    student_borrow_seq: list[int] = []

    for stu_id, b_id in issue_pairs:
        global_borrow_counts[b_id] += 1
        peer_book_sets[stu_id].add(b_id)
        if stu_id == student.id:
            student_borrow_seq.append(b_id)

    student_borrow_counts: Counter[int] = Counter(student_borrow_seq)
    student_borrowed_ids = set(student_borrow_seq)
    has_history = len(student_borrowed_ids) > 0

    # Student category frequency profile & top borrowed categories
    student_cat_counts: Counter[int] = Counter()
    student_cat_names: dict[int, str] = {}
    for b_id in student_borrow_seq:
        b = books_by_id.get(b_id)
        if b and b.category_id:
            student_cat_counts[b.category_id] += 1
            if b.category:
                student_cat_names[b.category_id] = b.category.name
    max_cat_freq = max(student_cat_counts.values()) if student_cat_counts else 0

    # Related category affinity: category-to-category content centroid + peer co-borrowed categories
    category_books_map: defaultdict[int, list[int]] = defaultdict(list)
    category_names_map: dict[int, str] = {}
    for b in all_books:
        if b.category_id:
            category_books_map[b.category_id].append(b.id)
            if b.category:
                category_names_map[b.category_id] = b.category.name

    # Build TF-IDF vector space across full catalog
    book_vectors, idf = _build_tfidf_space(all_books)
    borrowed_vectors = [book_vectors[bid] for bid in student_borrowed_ids if book_vectors.get(bid)]
    student_content_centroid = _merge_centroid(borrowed_vectors)

    related_category_scores: dict[int, tuple[float, Optional[str]]] = {}
    if has_history and student_cat_counts:
        cat_centroids: dict[int, dict[str, float]] = {
            cid: _merge_centroid([book_vectors[bid] for bid in bids if book_vectors.get(bid)])
            for cid, bids in category_books_map.items()
        }
        # Peer co-borrowed category weights
        peer_cat_cooccurrence: Counter[int] = Counter()
        for peer_id, peer_books in peer_book_sets.items():
            if peer_id == student.id or not peer_books:
                continue
            peer_cats = {books_by_id[bid].category_id for bid in peer_books if bid in books_by_id and books_by_id[bid].category_id}
            if peer_cats & set(student_cat_counts.keys()):
                for other_cid in peer_cats - set(student_cat_counts.keys()):
                    peer_cat_cooccurrence[other_cid] += 1
        max_peer_cat = max(peer_cat_cooccurrence.values()) if peer_cat_cooccurrence else 0

        for cid, cand_centroid in cat_centroids.items():
            if cid in student_cat_counts:
                continue
            best_sim = 0.0
            best_source_cat: Optional[str] = None
            for borrowed_cid in student_cat_counts:
                sim = _cosine_sim(cand_centroid, cat_centroids.get(borrowed_cid, {}))
                if sim > best_sim:
                    best_sim = sim
                    best_source_cat = student_cat_names.get(borrowed_cid)
            co_score = (peer_cat_cooccurrence.get(cid, 0) / float(max_peer_cat)) if max_peer_cat > 0 else 0.0
            combined_rel = min(1.0, (0.65 * best_sim) + (0.35 * co_score))
            if combined_rel > 0.05:
                if not best_source_cat and student_cat_counts:
                    top_cid = student_cat_counts.most_common(1)[0][0]
                    best_source_cat = student_cat_names.get(top_cid)
                related_category_scores[cid] = (combined_rel, best_source_cat)

    # Student explicit reading interests + department vector
    interest_text = f"{student.reading_interests or ''} {student.department or ''}".strip()
    student_interest_vec = _vectorize_tokens(_tokenize(interest_text) * 2, idf)

    # Collaborative Filtering: peer Jaccard similarity (pure anonymized book sets)
    raw_collab_scores: defaultdict[int, float] = defaultdict(float)
    if has_history:
        for peer_id, peer_books in peer_book_sets.items():
            if peer_id == student.id or not peer_books:
                continue
            intersection = len(student_borrowed_ids & peer_books)
            if intersection <= 0:
                continue
            union = len(student_borrowed_ids | peer_books)
            jaccard = intersection / float(union) if union > 0 else 0.0
            for candidate_bid in peer_books - student_borrowed_ids:
                raw_collab_scores[candidate_bid] += jaccard

    max_collab = max(raw_collab_scores.values()) if raw_collab_scores else 0.0
    max_global_pop = max(global_borrow_counts.values()) if global_borrow_counts else 0

    available_candidates = [
        b for b in all_books if b.id not in student_borrowed_ids and b.is_available
    ]
    unavailable_matching = sum(
        1 for b in all_books if b.id not in student_borrowed_ids and not b.is_available
    )

    # Fallback only when student already borrowed every other available book:
    # strictly avoid books borrowed repeatedly (>= 2 times) or currently active.
    active_ids = {
        row[0]
        for row in db.session.query(BookIssue.book_id)
        .filter(
            BookIssue.student_id == student.id,
            BookIssue.return_date.is_(None),
            BookIssue.status != BookIssue.STATUS_RETURNED,
        )
        .all()
    }
    if not available_candidates:
        available_candidates = [
            b
            for b in all_books
            if b.id not in active_ids and b.is_available and student_borrow_counts.get(b.id, 0) < 2
        ]

    total_books_count = max(1, len(all_books))
    scored: list[dict[str, Any]] = []

    for idx, book in enumerate(available_candidates):
        cat_name = book.category.name if book.category else "General"
        b_vec = book_vectors.get(book.id, {})

        # 1. Content-based similarity + identify closest borrowed book for explanation
        content_sim = _cosine_sim(student_content_centroid, b_vec) if has_history else 0.0
        best_match_title: Optional[str] = None
        if has_history:
            best_pair_sim = 0.0
            for prev_bid in student_borrowed_ids:
                pair_sim = _cosine_sim(book_vectors.get(prev_bid, {}), b_vec)
                if pair_sim > best_pair_sim:
                    best_pair_sim = pair_sim
                    prev_book = books_by_id.get(prev_bid)
                    if prev_book:
                        best_match_title = prev_book.title

        # 2. Category frequency affinity & related-category discovery
        cat_score = (
            (student_cat_counts.get(book.category_id, 0) / float(max_cat_freq))
            if max_cat_freq > 0
            else 0.0
        )
        related_cat_score, related_from_cat = related_category_scores.get(book.category_id, (0.0, None))

        # 3. Collaborative score
        collab_score = (
            (raw_collab_scores.get(book.id, 0.0) / float(max_collab))
            if max_collab > 0.0
            else 0.0
        )

        # 4. Reading interests + department similarity
        interest_score = _cosine_sim(student_interest_vec, b_vec) if student_interest_vec else 0.0

        # 5. Library-wide popularity
        popularity_score = (
            (global_borrow_counts.get(book.id, 0) / float(max_global_pop))
            if max_global_pop > 0
            else 0.0
        )

        # 6. Mild catalog recency tie-breaker
        recency_score = (total_books_count - idx) / float(total_books_count)

        if has_history:
            final_score = (
                (0.32 * content_sim)
                + (0.22 * cat_score)
                + (0.12 * related_cat_score)
                + (0.18 * collab_score)
                + (0.08 * interest_score)
                + (0.08 * popularity_score)
                + (0.01 * recency_score)
            )
            if book.id in student_borrowed_ids:
                final_score *= 0.35
        else:
            final_score = (
                (0.45 * interest_score)
                + (0.45 * popularity_score)
                + (0.10 * recency_score)
            )

        reason, strategy_tag = _select_reason(
            is_cold_start=not has_history,
            collab_score=collab_score,
            category_score=cat_score,
            related_cat_score=related_cat_score,
            content_score=content_sim,
            interest_score=interest_score,
            popularity_score=popularity_score,
            category_name=cat_name,
            related_from_cat=related_from_cat,
            best_match_title=best_match_title,
        )

        scored.append(
            {
                "id": book.id,
                "title": book.title,
                "author": book.author,
                "isbn": book.isbn,
                "category": cat_name,
                "category_id": book.category_id,
                "cover_image": book.cover_image,
                "available_copies": book.available_copies,
                "total_copies": book.total_copies,
                "is_available": book.is_available,
                "status_label": book.status_label,
                "reason": reason,
                "strategy_tag": strategy_tag,
                "score": round(final_score, 4),
            }
        )

    scored.sort(key=lambda item: (-item["score"], -item["available_copies"], item["title"].lower()))
    top_picks = scored[: max(1, limit)]

    return {
        "recommendations": top_picks,
        "mode": "hybrid" if has_history else ("cold_start" if top_picks else "empty"),
        "has_history": has_history,
        "unavailable_excluded_count": unavailable_matching,
        "available_catalog_count": len(available_candidates),
    }
