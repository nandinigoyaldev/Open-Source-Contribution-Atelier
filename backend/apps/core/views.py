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


class DLQListView(APIView):
    """
    GET /api/admin/dlq/

    Admin-only inspection endpoint for Celery Dead-Letter Queue entries.
    Supports filtering by ``task_name``, ``status``, and ``search``.
    """

    permission_classes = [IsAdminUser]

    def get(self, request):
        from django.db.models import Q
        from rest_framework.pagination import PageNumberPagination

        from apps.core.models import FailedTaskLedger
        from apps.core.serializers import FailedTaskLedgerSerializer

        qs = FailedTaskLedger.objects.all()

        task_name = request.query_params.get("task_name")
        if task_name:
            qs = qs.filter(task_name__icontains=task_name.strip())

        dlq_status = request.query_params.get("status")
        if dlq_status:
            qs = qs.filter(status=dlq_status.strip().lower())

        search = request.query_params.get("search")
        if search:
            term = search.strip()
            qs = qs.filter(
                Q(task_id__icontains=term)
                | Q(task_name__icontains=term)
                | Q(exception_type__icontains=term)
                | Q(exception_message__icontains=term)
                | Q(correlation_id__icontains=term)
            )

        paginator = PageNumberPagination()
        paginator.page_size = min(
            max(1, int(request.query_params.get("page_size", 25))), 100
        )
        page = paginator.paginate_queryset(qs, request, view=self)
        serializer = FailedTaskLedgerSerializer(page, many=True)
        return paginator.get_paginated_response(serializer.data)


class DLQReplayView(APIView):
    """
    POST /api/admin/dlq/{task_id}/replay/

    Re-enqueues a failed Celery task from the Dead-Letter Queue ledger.
    Accepts optional sanitized ``args`` / ``kwargs`` overrides in request body.
    """

    permission_classes = [IsAdminUser]

    def post(self, request, task_id: str):
        from django.shortcuts import get_object_or_404

        from apps.core.dlq import replay_dead_letter_entry
        from apps.core.models import AdminAuditLog, FailedTaskLedger
        from apps.core.serializers import FailedTaskLedgerSerializer

        entry = get_object_or_404(FailedTaskLedger, task_id=task_id)

        override_args = (
            request.data.get("args") if isinstance(request.data, dict) else None
        )
        override_kwargs = (
            request.data.get("kwargs") if isinstance(request.data, dict) else None
        )
        if override_args is not None and not isinstance(override_args, list):
            return Response(
                {"error": "invalid_args", "detail": "'args' must be a JSON list."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if override_kwargs is not None and not isinstance(override_kwargs, dict):
            return Response(
                {
                    "error": "invalid_kwargs",
                    "detail": "'kwargs' must be a JSON object.",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        ok, message, new_task_id = replay_dead_letter_entry(
            entry,
            override_args=override_args,
            override_kwargs=override_kwargs,
        )
        if not ok:
            return Response(
                {"error": "task_not_registered", "detail": message},
                status=status.HTTP_400_BAD_REQUEST,
            )

        AdminAuditLog.objects.create(
            actor=request.user,
            action="dlq.replay",
            target_type="FailedTaskLedger",
            target_id=entry.task_id,
            details={
                "task_name": entry.task_name,
                "replayed_task_id": new_task_id,
                "replayed_count": entry.replayed_count,
            },
        )
        return Response(
            {
                "status": "replayed",
                "message": message,
                "task_id": entry.task_id,
                "replayed_task_id": new_task_id,
                "entry": FailedTaskLedgerSerializer(entry).data,
            },
            status=status.HTTP_202_ACCEPTED,
        )


class DLQPurgeView(APIView):
    """
    DELETE /api/admin/dlq/{task_id}/purge/

    Permanently removes a failed task entry from the Dead-Letter Queue ledger.
    """

    permission_classes = [IsAdminUser]

    def delete(self, request, task_id: str):
        from django.shortcuts import get_object_or_404

        from apps.core.models import AdminAuditLog, FailedTaskLedger

        entry = get_object_or_404(FailedTaskLedger, task_id=task_id)
        task_name = entry.task_name
        entry.delete()

        AdminAuditLog.objects.create(
            actor=request.user,
            action="dlq.purge",
            target_type="FailedTaskLedger",
            target_id=task_id,
            details={"task_name": task_name},
        )
        return Response(
            {
                "status": "purged",
                "task_id": task_id,
                "task_name": task_name,
            },
            status=status.HTTP_200_OK,
        )
