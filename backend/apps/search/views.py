import logging
import re
import time

from django.conf import settings
from django.contrib.postgres.search import (
    SearchHeadline,
    SearchQuery,
    SearchRank,
    TrigramSimilarity,
)
from django.core.cache import cache
from django.db import connection
from django.db.models import Q
from django.db.models.functions import Greatest
from rest_framework import generics
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .meili_client import get_meili_index
from .models import SearchAnalytics, SearchDocument
from .serializers import SearchAnalyticsSerializer, SearchDocumentSerializer
from .utils import get_search_cache_version

logger = logging.getLogger(__name__)


def _get_slow_query_threshold_ms() -> int:
    return getattr(settings, "SLOW_QUERY_THRESHOLD_MS", 200)


# ---------------------------------------------------------------------------
# Pagination
# ---------------------------------------------------------------------------


class SearchPagination(PageNumberPagination):
    """Standard cursor-less pagination for search results."""

    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


# ---------------------------------------------------------------------------
# Analytics tracking
# ---------------------------------------------------------------------------


class TrackSearchView(generics.CreateAPIView):
    queryset = SearchAnalytics.objects.all()
    serializer_class = SearchAnalyticsSerializer
    permission_classes = [AllowAny]

    def perform_create(self, serializer):
        ip_address = self._get_client_ip()
        serializer.save(
            user=self.request.user if self.request.user.is_authenticated else None,
            ip_address=ip_address,
        )

    def _get_client_ip(self):
        x_forwarded_for = self.request.META.get("HTTP_X_FORWARDED_FOR")
        if x_forwarded_for:
            return x_forwarded_for.split(",")[0].strip()
        return self.request.META.get("REMOTE_ADDR")


# ---------------------------------------------------------------------------
# Unified search
# ---------------------------------------------------------------------------

# Options for SearchHeadline — wrap matched tokens in <mark> tags
_HEADLINE_OPTIONS = "StartSel=<mark>, StopSel=</mark>, MaxWords=35, MinWords=15"


class UnifiedSearchView(generics.ListAPIView):
    """
    Unified search API across all indexed models.

    Query parameters:
      q                   — required — the search term
      type                — optional — filter by content type (lesson, challenge, issue, user …)
      content_type_filter — optional — alias for type filter parameter
      page                — optional — page number (default 1)
      page_size           — optional — results per page (default 20, max 100)

    Strategy:
      1. Try Meilisearch for typo-tolerant, relevant full-text search.
      2. If Meilisearch fails or is not available, fall back to Postgres
         Full-Text Search with 'websearch' mode.
      3. If FTS returns nothing, fall back to Trigram similarity on the title.
    """

    serializer_class = SearchDocumentSerializer
    pagination_class = SearchPagination

    # ------------------------------------------------------------------ list

    def list(self, request, *args, **kwargs):
        q = request.query_params.get("q", "").strip()
        if not q:
            return Response({"count": 0, "next": None, "previous": None, "results": []})

        content_type_filter = (
            (
                request.query_params.get("type")
                or request.query_params.get("content_type_filter")
                or ""
            )
            .strip()
            .lower()
        )

        if content_type_filter:
            # Server-side validation rejecting special characters, single quotes, semicolons, and operators
            if not re.match(r"^[a-z0-9_-]{1,100}$", content_type_filter):
                raise ValidationError(
                    {
                        "type": [
                            "Invalid content_type_filter parameter. Special characters and filter "
                            "operators are not allowed."
                        ]
                    }
                )

        version = get_search_cache_version()
        page = request.query_params.get("page", "1")
        page_size = request.query_params.get("page_size", "")

        user = request.user if request.user.is_authenticated else None
        org_scope = (
            "admin"
            if (
                user
                and (
                    getattr(user, "is_staff", False)
                    or getattr(user, "is_superuser", False)
                )
            )
            else (str(getattr(user, "organization_id", "anon")) if user else "anon")
        )
        cache_key = (
            f"search_api:v{version}:org:{org_scope}:q:{q}:type:{content_type_filter}"
            f":page:{page}:page_size:{page_size}"
        )

        from apps.core.cache.stampede import stampede_protected_get_or_set

        def generate():
            threshold_ms = _get_slow_query_threshold_ms()
            queries_before = len(connection.queries)
            start = time.monotonic()

            queryset = self._build_queryset(q, content_type_filter)

            # Paginate
            page_obj = self.paginate_queryset(queryset)
            if page_obj is not None:
                serializer = self.get_serializer(page_obj, many=True)
                result = self.get_paginated_response(serializer.data).data
            else:
                serializer = self.get_serializer(queryset, many=True)
                result = serializer.data

            elapsed_ms = (time.monotonic() - start) * 1000
            if elapsed_ms >= threshold_ms:
                logger.warning(
                    "Slow search query detected: %.1fms (threshold %dms) "
                    "q=%r type=%r",
                    elapsed_ms,
                    threshold_ms,
                    q,
                    content_type_filter or None,
                )

            # Also check individual queries captured by Django
            slow_queries = connection.queries[queries_before:]
            for qry in slow_queries:
                try:
                    sql_time = float(qry.get("time", 0)) * 1000
                except (ValueError, TypeError):
                    continue
                if sql_time >= threshold_ms:
                    logger.warning(
                        "Slow DB query (%.1fms): %s",
                        sql_time,
                        qry.get("sql", "<unknown>"),
                    )

            if isinstance(result, dict) and "results" in result:
                result["meta"] = {
                    "query": q,
                    "type_filter": content_type_filter or "all",
                    "duration_ms": round(elapsed_ms, 2),
                    "permission_scope": org_scope,
                    "strategy": getattr(
                        self, "_last_strategy", "postgres_fts_cover_density"
                    ),
                    "explainable_strategy": {
                        "index_type": "Postgres GIN tsvector & Trigram",
                        "weights": {
                            "title": "A (1.0)",
                            "description": "B (0.4)",
                            "tags": "B (0.4)",
                            "body": "C (0.2)",
                        },
                        "ranking_algorithm": "ts_rank_cd (Cover Density)",
                        "tie_breaker": "Deterministic primary key order (-rank, -id)",
                    },
                }

            return result

        timeout = getattr(settings, "SEARCH_CACHE_TIMEOUT", 3600)
        data = stampede_protected_get_or_set(cache_key, generate, timeout=timeout)
        return Response(data)

    # ------------------------------------------------------------------ queryset

    @staticmethod
    def _get_permission_filter(request) -> Q:
        user = getattr(request, "user", None)
        if user and (
            getattr(user, "is_staff", False) or getattr(user, "is_superuser", False)
        ):
            return Q()
        user_org_id = (
            getattr(user, "organization_id", None)
            if user and getattr(user, "is_authenticated", False)
            else None
        )
        if user_org_id:
            return Q(organization_id__isnull=True) | Q(organization_id=user_org_id)
        return Q(organization_id__isnull=True)

    def _build_queryset(self, q: str, content_type_filter: str):
        """
        Build an annotated, ordered queryset or list of SearchDocument objects.
        Ensures permission isolation, deterministic ranking, and stable pagination.
        """
        perm_filter = self._get_permission_filter(getattr(self, "request", None))

        # 1. Try Meilisearch path
        index = get_meili_index()
        if index:
            try:
                search_options = {
                    "attributesToHighlight": ["title", "description", "body_text"],
                    "highlightStartTag": "<mark>",
                    "highlightEndTag": "</mark>",
                    "limit": 200,
                }
                if content_type_filter:
                    escaped_filter = content_type_filter.replace("\\", "\\\\").replace(
                        "'", "\\'"
                    )
                    search_options["filter"] = [
                        f"content_type_name = '{escaped_filter}'"
                    ]

                res = index.search(q, search_options)
                hits = res.get("hits", [])

                if hits:
                    doc_ids = [int(hit["id"]) for hit in hits]
                    docs = {
                        doc.id: doc
                        for doc in SearchDocument.objects.filter(id__in=doc_ids)
                        .filter(perm_filter)
                        .select_related("content_type")
                    }

                    ordered_docs = []
                    for hit in hits:
                        doc_id = int(hit["id"])
                        if doc_id in docs:
                            doc = docs[doc_id]
                            formatted = hit.get("_formatted", {})
                            doc.headline_title = formatted.get("title", doc.title)
                            doc.headline_description = formatted.get(
                                "description", doc.description
                            )
                            doc.headline_body = formatted.get(
                                "body_text", doc.body_text
                            )
                            ordered_docs.append(doc)

                    self._last_strategy = "meilisearch_rank"
                    return ordered_docs
            except Exception as exc:
                logger.warning(
                    "Meilisearch search failed, falling back to Postgres: %s", exc
                )

        base_qs = SearchDocument.objects.filter(perm_filter)

        if content_type_filter:
            base_qs = base_qs.filter(content_type_name=content_type_filter)

        # 2. SQLite fallback (local dev)
        if connection.vendor == "sqlite":
            self._last_strategy = "sqlite_substring_fallback"
            return (
                base_qs.filter(
                    Q(title__icontains=q)
                    | Q(description__icontains=q)
                    | Q(body_text__icontains=q)
                )
                .distinct()
                .order_by("-id")
            )

        # 3. Postgres FTS / Trigram fallback paths
        try:
            search_query = SearchQuery(q, search_type="websearch")
        except Exception:
            search_query = SearchQuery(q, search_type="raw")

        # --- FTS path -------------------------------------------------------
        fts_qs = (
            base_qs.filter(search_vector=search_query)
            .annotate(
                rank=SearchRank(
                    "search_vector",
                    search_query,
                    weights=[0.1, 0.2, 0.4, 1.0],  # D, C, B, A
                    cover_density=True,
                ),
                headline_title=SearchHeadline(
                    "title",
                    search_query,
                    config="english",
                    highlight_all=False,
                    options=_HEADLINE_OPTIONS,
                ),
                headline_description=SearchHeadline(
                    "description",
                    search_query,
                    config="english",
                    highlight_all=False,
                    options=_HEADLINE_OPTIONS,
                ),
                headline_body=SearchHeadline(
                    "body_text",
                    search_query,
                    config="english",
                    highlight_all=False,
                    options=_HEADLINE_OPTIONS,
                ),
            )
            .distinct()
        )

        threshold_ms = _get_slow_query_threshold_ms()
        fts_start = time.monotonic()
        fts_has_results = fts_qs.exists()
        fts_elapsed_ms = (time.monotonic() - fts_start) * 1000
        if fts_elapsed_ms >= threshold_ms:
            logger.warning(
                "Slow FTS exists() query: %.1fms (threshold %dms) q=%r",
                fts_elapsed_ms,
                threshold_ms,
                q,
            )
        if fts_has_results:
            self._last_strategy = "postgres_fts_cover_density"
            return fts_qs.order_by("-rank", "-id")

        # --- Trigram fallback (typo tolerance) ------------------------------
        self._last_strategy = "postgres_trigram_similarity"
        return (
            base_qs.annotate(
                similarity=Greatest(
                    TrigramSimilarity("title", q), TrigramSimilarity("description", q)
                )
            )
            .filter(similarity__gt=0.20)
            .distinct()
            .order_by("-similarity", "-id")
        )
