import logging
import time
from datetime import timedelta
from typing import Dict

from django.core.cache import cache
from django.db.models import Avg, Count, Max
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView

logger = logging.getLogger(__name__)

# Prometheus metrics setup (safe duplicate registration handling)
try:
    from prometheus_client import Counter

    I18N_MISSING_KEYS_TOTAL = Counter(
        "i18n_missing_translation_keys_total",
        "Total missing translation key lookups",
        ["locale", "type"],
    )
    I18N_FALLBACK_TOTAL = Counter(
        "i18n_fallback_resolution_total",
        "Total locale fallback resolutions",
        ["requested_locale", "resolved_locale"],
    )
except Exception:
    I18N_MISSING_KEYS_TOTAL = None
    I18N_FALLBACK_TOTAL = None

from apps.core.middleware.db_pool_monitor import (
    CACHE_KEY_HISTORY,
    CACHE_KEY_LATEST,
    fetch_postgres_pool_stats,
    get_conn_max_age,
)
from apps.core.models import PerformanceSample


class PerformanceDashboardView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        now = timezone.now()
        seven_days_ago = now - timedelta(days=7)

        qs = PerformanceSample.objects.filter(timestamp__gte=seven_days_ago)

        # DB-agnostic percentiles computation in Python
        hourly_groups = {}
        for sample in qs.values("timestamp", "duration_ms", "db_query_count"):
            hr = sample["timestamp"].replace(minute=0, second=0, microsecond=0)
            if hr not in hourly_groups:
                hourly_groups[hr] = {"durations": [], "queries": []}
            hourly_groups[hr]["durations"].append(sample["duration_ms"])
            hourly_groups[hr]["queries"].append(sample["db_query_count"])

        hourly_trends = []
        for hr, data in sorted(hourly_groups.items()):
            durations = sorted(data["durations"])
            count = len(durations)
            hourly_trends.append(
                {
                    "hour": hr.isoformat(),
                    "count": count,
                    "p50": durations[int(count * 0.5)] if count else 0,
                    "p95": durations[int(count * 0.95)] if count else 0,
                    "p99": durations[int(count * 0.99)] if count else 0,
                    "avg_duration": sum(durations) / count if count else 0,
                    "avg_queries": sum(data["queries"]) / count if count else 0,
                }
            )

        # Top 10 slowest endpoints (by average duration)
        top_slowest = (
            qs.values("view_name", "method")
            .annotate(
                avg_duration=Avg("duration_ms"),
                max_duration=Max("duration_ms"),
                avg_queries=Avg("db_query_count"),
                count=Count("id"),
            )
            .order_by("-avg_duration")[:20]
        )

        return Response(
            {"hourly_trends": hourly_trends, "top_slowest_endpoints": list(top_slowest)}
        )


class I18nDetectView(APIView):
    permission_classes = []

    def get(self, request):
        accept_lang = request.headers.get("Accept-Language", "")
        langs = [lang.split(";")[0].strip() for lang in accept_lang.split(",") if lang]
        locale = "en"
        supported = ["en", "fr", "es", "hi", "pt-BR", "zh-CN", "ar", "de", "ja"]

        for lang in langs:
            if lang in supported:
                locale = lang
                break
            prefix = lang.split("-")[0]
            if prefix in supported:
                locale = prefix
                break

        fallback_chain = [locale]
        if locale != "en":
            prefix = locale.split("-")[0]
            if prefix != locale and prefix not in fallback_chain:
                fallback_chain.append(prefix)
            fallback_chain.append("en")

        return Response({"locale": locale, "fallback_chain": fallback_chain})


class I18nTelemetryView(APIView):
    """
    Receives runtime telemetry beacons from frontend clients for missing
    translation keys, locale fallback resolutions, and ICU formatting errors.
    """

    permission_classes = [AllowAny]

    def post(self, request):
        events = request.data.get("events", [])
        if not isinstance(events, list):
            return Response(
                {"error": "Invalid format, 'events' list required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        recorded = 0
        now_iso = timezone.now().isoformat()
        aggregates = cache.get("i18n_telemetry_aggregates") or {}
        recent_log = cache.get("i18n_telemetry_recent_events") or []

        for item in events:
            if not isinstance(item, dict):
                continue
            key = str(item.get("key", "")).strip()
            event_type = str(item.get("type", "missing_key"))
            locale = str(item.get("locale", "unknown"))
            resolved = str(item.get("resolved_locale", ""))
            count = int(item.get("count", 1))

            if not key:
                continue

            recorded += count

            # Prometheus metric
            if event_type == "fallback_hit" and I18N_FALLBACK_TOTAL:
                I18N_FALLBACK_TOTAL.labels(
                    requested_locale=locale, resolved_locale=resolved or "en"
                ).inc(count)
            elif I18N_MISSING_KEYS_TOTAL:
                I18N_MISSING_KEYS_TOTAL.labels(locale=locale, type=event_type).inc(
                    count
                )

            # In-memory aggregate cache
            agg_key = f"{locale}:{key}"
            if agg_key not in aggregates:
                aggregates[agg_key] = {
                    "key": key,
                    "locale": locale,
                    "type": event_type,
                    "resolved_locale": resolved,
                    "count": 0,
                    "first_seen": now_iso,
                    "last_seen": now_iso,
                    "url": item.get("url", ""),
                }
            aggregates[agg_key]["count"] += count
            aggregates[agg_key]["last_seen"] = now_iso

            recent_log.append(
                {
                    "key": key,
                    "locale": locale,
                    "type": event_type,
                    "resolved_locale": resolved,
                    "count": count,
                    "timestamp": now_iso,
                    "url": item.get("url", ""),
                }
            )

            if event_type == "missing_key":
                logger.warning(
                    "Missing translation key reported: [%s] '%s' (%d hits)",
                    locale,
                    key,
                    count,
                    extra={"i18n_event": item},
                )

        # Keep recent log bounded to 200 items
        recent_log = recent_log[-200:]
        cache.set("i18n_telemetry_aggregates", aggregates, timeout=86400)
        cache.set("i18n_telemetry_recent_events", recent_log, timeout=86400)

        return Response(
            {"status": "accepted", "events_recorded": recorded},
            status=status.HTTP_202_ACCEPTED,
        )


class I18nTelemetrySummaryView(APIView):
    """
    Exposes aggregated translation key telemetry for maintainers & dashboard.
    GET /api/i18n/telemetry/summary/
    """

    permission_classes = [IsAdminUser]

    def get(self, request):
        aggregates = cache.get("i18n_telemetry_aggregates") or {}
        recent_log = cache.get("i18n_telemetry_recent_events") or []

        # Group by locale
        by_locale: Dict[str, int] = {}
        top_keys = sorted(aggregates.values(), key=lambda x: x["count"], reverse=True)[
            :50
        ]

        for item in aggregates.values():
            loc = item["locale"]
            by_locale[loc] = by_locale.get(loc, 0) + item["count"]

        return Response(
            {
                "total_tracked_keys": len(aggregates),
                "total_occurrences": sum(by_locale.values()),
                "by_locale": by_locale,
                "top_missing_or_fallback_keys": top_keys,
                "recent_events": recent_log[-20:],
            }
        )


class DbPoolStatusView(APIView):
    """
    Exposes aggregated database pool status metrics and suggested CONN_MAX_AGE.
    GET /api/admin/db/pool
    """

    permission_classes = [IsAdminUser]

    def get(self, request):
        now = time.time()

        # Retrieve latest metrics snapshot
        latest = cache.get(CACHE_KEY_LATEST)
        if not latest:
            active, idle, total, _ = fetch_postgres_pool_stats()
            latest = {
                "active": active,
                "idle": idle,
                "total": total,
                "wait_time_ms": 0.0,
            }

        active = int(latest.get("active", 1))
        idle = int(latest.get("idle", 0))
        total = int(latest.get("total", 1))

        # Retrieve metric history from cache
        history = cache.get(CACHE_KEY_HISTORY) or []

        # Filter last 60 seconds of history
        recent_60s = [e for e in history if e.get("timestamp", 0) >= (now - 60)]
        if recent_60s:
            avg_wait_time_60s = sum(
                e.get("wait_time_ms", 0.0) for e in recent_60s
            ) / len(recent_60s)
        else:
            avg_wait_time_60s = float(latest.get("wait_time_ms", 0.0))

        # Calculate 5-minute stats for suggested CONN_MAX_AGE calculation
        recent_5m = [e for e in history if e.get("timestamp", 0) >= (now - 300)]
        current_age = get_conn_max_age()
        suggested_age = current_age

        if recent_5m:
            avg_idle_5m = sum(e.get("idle", 0) for e in recent_5m) / len(recent_5m)
            avg_total_5m = sum(e.get("total", 0) for e in recent_5m) / len(recent_5m)
            avg_wait_5m = sum(e.get("wait_time_ms", 0.0) for e in recent_5m) / len(
                recent_5m
            )

            if avg_total_5m > 0 and (avg_idle_5m / avg_total_5m) > 0.5:
                suggested_age = max(30, int(current_age * 0.9))
            elif avg_wait_5m > 100.0:
                suggested_age = min(600, max(current_age + 1, int(current_age * 1.1)))

        return Response(
            {
                "current_pool_size": total,
                "active": active,
                "idle": idle,
                "total": total,
                "avg_wait_time_ms": round(avg_wait_time_60s, 2),
                "suggested_conn_max_age": suggested_age,
                "current_conn_max_age": current_age,
            }
        )


class TelemetryStreamExportView(APIView):
    """
    GET /api/admin/core/telemetry/export/?format=csv|ndjson
    GET /api/monitoring/telemetry/export/?format=csv|ndjson

    Admin-only streaming export of raw ``PerformanceSample`` telemetry via Django's
    ``.iterator(chunk_size=1000)``, supporting HTTP ``Range`` resume and SHA-256
    checksums.
    """

    permission_classes = [IsAdminUser]

    def get(self, request):
        from apps.data_exports import streaming

        try:
            export_format, chunk_size, since, until, after_pk = (
                streaming.parse_export_request_params(request, default_format="ndjson")
            )
        except ValueError as exc:
            return Response(
                {"error": "invalid_parameters", "detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        queryset = PerformanceSample.objects.all()
        view_name = request.query_params.get("view_name")
        if view_name:
            queryset = queryset.filter(view_name=view_name)
        method = request.query_params.get("method")
        if method:
            queryset = queryset.filter(method__iexact=method)

        try:
            queryset = streaming.apply_stream_filters(
                queryset,
                time_field="timestamp",
                since=since,
                until=until,
                after_pk=after_pk,
            )
        except ValueError as exc:
            return Response(
                {"error": "invalid_parameters", "detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        columns = [
            "id",
            "view_name",
            "method",
            "duration_ms",
            "db_query_count",
            "db_duration_ms",
            "cache_hits",
            "cache_misses",
            "serialization_ms",
            "timestamp",
            "user_id",
        ]
        queryset = queryset.order_by("timestamp", "id").values(*columns)
        stamp = timezone.now().strftime("%Y%m%dT%H%M%SZ")
        return streaming.streaming_queryset_response(
            queryset,
            request=request,
            columns=columns,
            export_format=export_format,
            filename=f"raw_telemetry_{stamp}.{export_format}",
            chunk_size=chunk_size,
            extra_metadata={"dataset": "performance_samples"},
        )
