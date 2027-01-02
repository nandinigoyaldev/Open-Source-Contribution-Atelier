import re
from dataclasses import dataclass
from typing import Iterable, List, Optional


@dataclass
class NoteRecord:
    note_id: str
    owner_id: str
    title: str
    body: str
    is_deleted: bool = False


def _simple_stem(token: str) -> str:
    """Lightweight English suffix stemmer for deterministic non-DB unit tests."""
    word = token.lower()
    for suffix in ("ing", "ed", "es", "s"):
        if len(word) > len(suffix) + 2 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def _tokenize(text: str) -> List[str]:
    return re.findall(r"[A-Za-z0-9]+", text)


def _highlight(text: str, query_stems: set[str]) -> str:
    def _replace(match: re.Match) -> str:
        word = match.group(0)
        return f"<mark>{word}</mark>" if _simple_stem(word) in query_stems else word

    return re.sub(r"[A-Za-z0-9]+", _replace, text)


def build_postgres_fts_queryset(queryset, *, user_id: str, query: str):
    """
    Apply PostgreSQL full-text search using the generated `search_vector` column,
    relevance ranking (`SearchRank`), and highlighted snippets (`SearchHeadline`),
    strictly scoped to `user_id` and excluding soft-deleted rows.
    """
    from django.contrib.postgres.search import SearchHeadline, SearchQuery, SearchRank
    from django.db.models import F

    search_query = SearchQuery(query, config="english", search_type="websearch")
    return (
        queryset.filter(owner_id=user_id, is_deleted=False, search_vector=search_query)
        .annotate(
            rank=SearchRank(F("search_vector"), search_query),
            title_headline=SearchHeadline(
                "title",
                search_query,
                config="english",
                start_sel="<mark>",
                stop_sel="</mark>",
            ),
            body_headline=SearchHeadline(
                "body",
                search_query,
                config="english",
                start_sel="<mark>",
                stop_sel="</mark>",
            ),
        )
        .order_by("-rank")
    )


def search_notes(
    notes: Iterable[NoteRecord],
    *,
    user_id: str,
    query: str,
    limit: Optional[int] = None,
) -> List[dict]:
    """
    Search notes strictly for `user_id`, excluding soft-deleted notes.
    Matches title (weight 2.0) and body (weight 1.0) with stemming, ranks by score,
    and returns highlighted snippets.
    """
    query_tokens = _tokenize(query)
    if not query_tokens:
        return []

    query_stems = {_simple_stem(t) for t in query_tokens}
    results: List[dict] = []

    for note in notes:
        if note.owner_id != user_id or note.is_deleted:
            continue

        title_stems = [_simple_stem(t) for t in _tokenize(note.title)]
        body_stems = [_simple_stem(t) for t in _tokenize(note.body)]

        title_hits = sum(1 for s in title_stems if s in query_stems)
        body_hits = sum(1 for s in body_stems if s in query_stems)
        rank = (title_hits * 2.0) + (body_hits * 1.0)

        if rank <= 0:
            continue

        results.append(
            {
                "note_id": note.note_id,
                "title": note.title,
                "rank": rank,
                "title_snippet": _highlight(note.title, query_stems),
                "body_snippet": _highlight(note.body, query_stems),
            }
        )

    results.sort(key=lambda item: item["rank"], reverse=True)
    return results[:limit] if limit is not None else results
