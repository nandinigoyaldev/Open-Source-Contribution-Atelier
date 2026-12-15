"""
Issue similarity and duplicate detection service.

Compares candidate issue reports (title + body/description) against recent open
issues using token overlap on normalised text with English stopwords removed.
"""

import re
import unicodedata
from datetime import timedelta
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, cast

from django.utils import timezone

DEFAULT_SIMILARITY_THRESHOLD = 0.25
DEFAULT_RECENT_DAYS = 90
DEFAULT_MAX_CANDIDATES = 200
DEFAULT_LIMIT = 3
MIN_COMMON_TOKENS = 2

_BRACKET_PREFIX_RE = re.compile(r"^\s*(?:[\[\(][^\]\)]{0,40}[\]\)]\s*)+")
_CONVENTIONAL_PREFIX_RE = re.compile(
    r"^\s*(?:bug|feature|feat|fix|enhancement|docs?|chore|refactor|task|issue|request)"
    r"(?:\([^)]*\))?\s*[:\-]\s*",
    re.IGNORECASE,
)
_NON_WORD_RE = re.compile(r"[^\w\s]|_", re.UNICODE)

STOPWORDS: FrozenSet[str] = frozenset(
    {
        "a",
        "about",
        "above",
        "after",
        "again",
        "against",
        "all",
        "also",
        "am",
        "an",
        "and",
        "any",
        "are",
        "aren",
        "as",
        "at",
        "be",
        "because",
        "been",
        "before",
        "being",
        "below",
        "between",
        "both",
        "but",
        "by",
        "can",
        "cannot",
        "could",
        "couldn",
        "d",
        "did",
        "didn",
        "do",
        "does",
        "doesn",
        "doing",
        "don",
        "down",
        "during",
        "each",
        "else",
        "etc",
        "few",
        "for",
        "from",
        "further",
        "get",
        "gets",
        "got",
        "had",
        "hadn",
        "has",
        "hasn",
        "have",
        "haven",
        "having",
        "he",
        "her",
        "here",
        "hers",
        "herself",
        "him",
        "himself",
        "his",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "isn",
        "it",
        "its",
        "itself",
        "just",
        "ll",
        "m",
        "may",
        "me",
        "might",
        "more",
        "most",
        "must",
        "my",
        "myself",
        "no",
        "nor",
        "not",
        "now",
        "of",
        "off",
        "on",
        "once",
        "only",
        "or",
        "other",
        "our",
        "ours",
        "ourselves",
        "out",
        "over",
        "own",
        "re",
        "s",
        "same",
        "shall",
        "she",
        "should",
        "shouldn",
        "so",
        "some",
        "such",
        "t",
        "than",
        "that",
        "the",
        "their",
        "theirs",
        "them",
        "themselves",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "to",
        "too",
        "under",
        "until",
        "up",
        "ve",
        "very",
        "was",
        "wasn",
        "we",
        "were",
        "weren",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "whom",
        "whose",
        "why",
        "will",
        "with",
        "without",
        "won",
        "would",
        "wouldn",
        "yet",
        "you",
        "your",
        "yours",
        "yourself",
        "yourselves",
    }
)


def normalize_text(text: str, *, strip_prefixes: bool = False) -> str:
    """
    Normalize text for duplicate comparison.

    Applies NFKC normalization, optionally removes leading bracket/conventional
    tags (e.g. ``[Bug]`` or ``bug:``), lowercases, replaces punctuation and
    underscores with spaces, and collapses whitespace.
    """
    normalized = unicodedata.normalize("NFKC", text or "")
    if strip_prefixes:
        normalized = _BRACKET_PREFIX_RE.sub("", normalized)
        normalized = _CONVENTIONAL_PREFIX_RE.sub("", normalized)
    normalized = _NON_WORD_RE.sub(" ", normalized.lower())
    return " ".join(normalized.split())


def tokenize(text: str, *, strip_prefixes: bool = False) -> List[str]:
    """
    Normalize text and return non-stopword tokens in order of appearance.
    """
    normalized = normalize_text(text, strip_prefixes=strip_prefixes)
    if not normalized:
        return []
    return [
        tok
        for tok in normalized.split()
        if tok not in STOPWORDS and (len(tok) > 1 or tok.isdigit())
    ]


def extract_token_set(text: str, *, strip_prefixes: bool = False) -> FrozenSet[str]:
    """Return the unique set of meaningful tokens extracted from ``text``."""
    return frozenset(tokenize(text, strip_prefixes=strip_prefixes))


def compute_token_overlap(tokens_a: FrozenSet[str], tokens_b: FrozenSet[str]) -> float:
    """Compute Jaccard token overlap between two token sets."""
    if not tokens_a or not tokens_b:
        return 0.0
    union_size = len(tokens_a | tokens_b)
    if union_size == 0:
        return 0.0
    return len(tokens_a & tokens_b) / union_size


def compute_issue_similarity(
    title_a: str,
    body_a: str,
    title_b: str,
    body_b: str,
) -> float:
    """
    Compute similarity in [0.0, 1.0] between two issues using token overlap on
    normalised title and body text with stopwords removed.
    """
    title_tokens_a = extract_token_set(title_a, strip_prefixes=True)
    title_tokens_b = extract_token_set(title_b, strip_prefixes=True)
    body_tokens_a = extract_token_set(body_a)
    body_tokens_b = extract_token_set(body_b)

    combined_a = title_tokens_a | body_tokens_a
    combined_b = title_tokens_b | body_tokens_b

    if not combined_a or not combined_b:
        return 0.0

    common_count = len(combined_a & combined_b)
    if common_count == 0:
        return 0.0

    if combined_a == combined_b:
        return 1.0

    combined_score = compute_token_overlap(combined_a, combined_b)

    if title_tokens_a and title_tokens_b:
        title_score = compute_token_overlap(title_tokens_a, title_tokens_b)
        score = 0.5 * title_score + 0.5 * combined_score
    else:
        score = combined_score

    # Suppress incidental single-word overlap (e.g. sharing only "error") unless
    # the normalized token sets are an exact match.
    if common_count < MIN_COMMON_TOKENS and score < 1.0:
        return 0.0

    return round(score, 4)


def _extract_candidate_fields(candidate: Any) -> Dict[str, Any]:
    """Normalize a model instance or mapping into a plain dict."""
    if isinstance(candidate, dict):
        issue_id = candidate.get("id")
        title = candidate.get("title", "") or ""
        body = candidate.get("description")
        if body is None:
            body = candidate.get("body", "")
        status = candidate.get("status", "Open")
        issue_type = candidate.get("issue_type", "Other")
        url_path = candidate.get("url_path", "") or ""
        created_at = candidate.get("created_at")
    else:
        issue_id = getattr(candidate, "id", None)
        title = getattr(candidate, "title", "") or ""
        body = getattr(candidate, "description", None)
        if body is None:
            body = getattr(candidate, "body", "")
        status = getattr(candidate, "status", "Open")
        issue_type = getattr(candidate, "issue_type", "Other")
        url_path = getattr(candidate, "url_path", "") or ""
        created_at = getattr(candidate, "created_at", None)

    return {
        "id": issue_id,
        "title": title,
        "body": body or "",
        "status": status,
        "issue_type": issue_type,
        "url_path": url_path,
        "created_at": created_at,
    }


def _build_issue_url(issue_id: Any) -> str:
    if issue_id is None:
        return ""
    return f"/issues/{issue_id}"


def find_similar_issues(
    title: str,
    body: str = "",
    *,
    candidates: Optional[Iterable[Any]] = None,
    threshold: float = DEFAULT_SIMILARITY_THRESHOLD,
    limit: int = DEFAULT_LIMIT,
    recent_days: Optional[int] = DEFAULT_RECENT_DAYS,
    max_candidates: int = DEFAULT_MAX_CANDIDATES,
    exclude_id: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """
    Find up to ``limit`` recent open issues most similar to ``title`` and ``body``.

    When ``candidates`` is not supplied, queries recent open ``IssueReport``
    records from the database.
    """
    if not (title or "").strip() and not (body or "").strip():
        return []

    query_tokens = extract_token_set(title, strip_prefixes=True) | extract_token_set(
        body
    )
    if not query_tokens:
        return []

    if candidates is None:
        from apps.issues.models import IssueReport

        qs = cast(Any, IssueReport).objects.filter(status=IssueReport.Status.OPEN)
        if recent_days is not None:
            cutoff = timezone.now() - timedelta(days=recent_days)
            qs = qs.filter(created_at__gte=cutoff)
        if exclude_id is not None:
            qs = qs.exclude(pk=exclude_id)
        candidate_iter: Iterable[Any] = qs.order_by("-created_at").only(
            "id",
            "title",
            "description",
            "issue_type",
            "status",
            "url_path",
            "created_at",
        )[:max_candidates]
    else:
        candidate_iter = candidates

    matches: List[Dict[str, Any]] = []
    for raw_candidate in candidate_iter:
        item = _extract_candidate_fields(raw_candidate)
        if exclude_id is not None and item["id"] == exclude_id:
            continue
        if item["status"] != "Open":
            continue

        score = compute_issue_similarity(title, body, item["title"], item["body"])
        if score < threshold:
            continue

        candidate_tokens = extract_token_set(
            item["title"], strip_prefixes=True
        ) | extract_token_set(item["body"])
        matched_tokens = sorted(query_tokens & candidate_tokens)

        created_at = item["created_at"]
        created_at_iso = (
            created_at.isoformat() if hasattr(created_at, "isoformat") else created_at
        )

        matches.append(
            {
                "id": item["id"],
                "title": item["title"],
                "status": item["status"],
                "issue_type": item["issue_type"],
                "url": _build_issue_url(item["id"]),
                "url_path": item["url_path"],
                "similarity": score,
                "matched_tokens": matched_tokens,
                "created_at": created_at_iso,
            }
        )

    matches.sort(key=lambda m: (-m["similarity"], -(m["id"] or 0)))
    return matches[:limit]
