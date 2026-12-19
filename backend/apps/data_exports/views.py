import re
from typing import cast

from django.http import FileResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from . import datasets, runner
from .audit import record_export_event
from .models import ExportJob
from .tasks import enqueue

RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")
BLOCK = 64 * 1024


def _active_limit() -> int:
    from django.conf import settings

    return int(getattr(settings, "EXPORT_MAX_ACTIVE_PER_USER", 2))


def serialize(job: ExportJob, request=None) -> dict:
    total = cast("int | None", job.total_rows)
    percent = None
    if job.status == ExportJob.COMPLETED:
        percent = 100
    elif total:
        percent = min(99, int(cast(int, job.rows_written) * 100 / total))
    elif total == 0 and job.status != ExportJob.QUEUED:
        percent = 100 if job.status == ExportJob.COMPLETED else 0
    data = {
        "id": str(job.id),
        "dataset": job.dataset,
        "format": job.file_format,
        "status": job.status,
        "rows_written": job.rows_written,
        "total_rows": total,
        "bytes_written": job.bytes_written,
        "progress_percent": percent,
        "attempts": job.attempts,
        "error": job.error,
        "cancel_requested": job.cancel_requested,
        "created_at": job.created_at,
        "finished_at": job.finished_at,
        "expires_at": job.expires_at,
        "downloadable": job.is_downloadable,
    }
    if job.is_downloadable:
        data["sha256"] = job.sha256
        if request is not None:
            data["download_url"] = request.build_absolute_uri(
                f"/api/exports/{job.id}/download/"
            )
    return data


class ExportDocumentationView(APIView):
    """Provides privacy, retention, and documented exclusions metadata for account data export."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        datasets_info = {
            d.key: {
                "label": d.label,
                "columns": d.columns,
                "excluded_fields": list(d.exclude),
            }
            for d in datasets.all_datasets()
        }
        return Response(
            {
                "datasets": datasets_info,
                "documented_exclusions": datasets.get_documented_exclusions(),
            }
        )


class ExportListCreateView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        jobs = ExportJob.objects.filter(user=request.user)[:50]
        return Response(
            {
                "datasets": [
                    {
                        "key": d.key,
                        "label": d.label,
                        "columns": d.columns,
                        "excluded_fields": list(d.exclude),
                    }
                    for d in datasets.all_datasets()
                ],
                "formats": [f for f, _ in ExportJob.FORMAT_CHOICES],
                "documented_exclusions": datasets.get_documented_exclusions(),
                "results": [serialize(j, request) for j in jobs],
            }
        )

    def post(self, request):
        key = request.data.get("dataset")
        file_format = request.data.get("format", "csv")
        try:
            dataset = datasets.get_dataset(str(key))
        except datasets.UnknownDataset:
            return Response(
                {
                    "error": "unknown_dataset",
                    "datasets": [d.key for d in datasets.all_datasets()],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if file_format not in dict(ExportJob.FORMAT_CHOICES):
            return Response(
                {
                    "error": "unsupported_format",
                    "formats": [f for f, _ in ExportJob.FORMAT_CHOICES],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Repeat request handling: if an export for this dataset and format is already running/queued,
        # return the existing job gracefully rather than erroring or creating duplicates.
        existing_active = (
            ExportJob.objects.filter(
                user=request.user,
                dataset=dataset.key,
                file_format=file_format,
                status__in=ExportJob.ACTIVE_STATUSES,
            )
            .order_by("-created_at")
            .first()
        )
        if existing_active:
            return Response(
                serialize(existing_active, request), status=status.HTTP_200_OK
            )

        active = ExportJob.objects.filter(
            user=request.user, status__in=ExportJob.ACTIVE_STATUSES
        ).count()
        if active >= _active_limit():
            return Response(
                {
                    "error": "too_many_active_exports",
                    "detail": "Wait for a running export to finish or cancel it.",
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        job = ExportJob.objects.create(
            user=request.user,
            dataset=dataset.key,
            file_format=file_format,
            total_rows=datasets.count_rows(dataset, request.user),
        )
        record_export_event(job, "requested", total_rows=job.total_rows)
        enqueue(job.id)
        job.refresh_from_db()
        return Response(serialize(job, request), status=status.HTTP_202_ACCEPTED)


class ExportDetailView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        job = get_object_or_404(ExportJob, pk=pk, user=request.user)
        return Response(serialize(job, request))


class ExportCancelView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        job = get_object_or_404(ExportJob, pk=pk, user=request.user)
        if not job.is_active:
            return Response(
                {"error": "not_active", "status": job.status},
                status=status.HTTP_409_CONFLICT,
            )
        ExportJob.objects.filter(
            pk=job.pk, status__in=ExportJob.ACTIVE_STATUSES
        ).update(cancel_requested=True)
        # A job that has not started has no worker to notice the request: cancel it right away.
        cancelled = ExportJob.objects.filter(pk=job.pk, status=ExportJob.QUEUED).update(
            status=ExportJob.CANCELLED, finished_at=timezone.now()
        )
        if cancelled:
            runner.remove_file(runner.part_path(job))
            record_export_event(job, "cancelled")
        job.refresh_from_db()
        return Response(serialize(job, request), status=status.HTTP_202_ACCEPTED)


class ExportDownloadView(APIView):
    """Download a finished export. Supports ``Range`` so an interrupted download can resume."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        job = get_object_or_404(ExportJob, pk=pk, user=request.user)
        if job.status == ExportJob.EXPIRED or (
            job.status == ExportJob.COMPLETED and not job.is_downloadable
        ):
            return Response({"error": "expired"}, status=status.HTTP_410_GONE)
        if job.status != ExportJob.COMPLETED:
            return Response(
                {"error": "not_ready", "status": job.status},
                status=status.HTTP_409_CONFLICT,
            )

        path = runner.export_root() / job.file_name
        if not path.is_file():
            return Response({"error": "expired"}, status=status.HTTP_410_GONE)

        size = path.stat().st_size
        filename = f"{job.dataset}-{job.created_at:%Y%m%d}.{job.file_format}"
        content_type = runner.CONTENT_TYPES[job.file_format]
        headers = {
            "Accept-Ranges": "bytes",
            "ETag": f'"{job.sha256}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        }

        spec = request.headers.get("Range")
        if not spec or spec.strip().startswith("bytes=0-"):
            # One event per download; later ranges of a resumed download are not new downloads.
            record_export_event(job, "downloaded", bytes=size)
        if not spec:
            response = FileResponse(
                open(path, "rb"),
                as_attachment=True,
                filename=filename,
                content_type=content_type,
            )
            for key, value in headers.items():
                response[key] = value
            response["Content-Length"] = str(size)
            return response

        match = RANGE.match(spec.strip())
        start = end = None
        if match and (match.group(1) or match.group(2)):
            if match.group(1):
                start = int(match.group(1))
                end = int(match.group(2)) if match.group(2) else size - 1
            else:  # "bytes=-N": the last N bytes
                start = max(0, size - int(match.group(2)))
                end = size - 1
            end = min(end, size - 1)
        if start is None or end is None or start >= size or end < start:
            response = Response(status=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE)
            response["Content-Range"] = f"bytes */{size}"
            return response

        length = end - start + 1

        def stream():
            with open(path, "rb") as fh:
                fh.seek(start)
                left = length
                while left > 0:
                    block = fh.read(min(BLOCK, left))
                    if not block:
                        break
                    left -= len(block)
                    yield block

        response = StreamingHttpResponse(
            stream(), status=206, content_type=content_type
        )
        for key, value in headers.items():
            response[key] = value
        response["Content-Range"] = f"bytes {start}-{end}/{size}"
        response["Content-Length"] = str(length)
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response


class StreamingExportView(APIView):
    """
    Direct streaming export endpoint for multi-gigabyte raw telemetry and event datasets.

    GET /api/exports/stream/?dataset=<key>&format=csv|ndjson
    GET /api/exports/stream/<dataset_key>/?format=csv|ndjson

    Uses Django ``.iterator(chunk_size=1000)``, supports HTTP ``Range`` headers for
    resumable multi-part downloads, and emits SHA-256 streaming checksums.
    """

    permission_classes = [permissions.IsAuthenticated]

    _STREAM_SPECS = {
        "domain_events": {
            "aliases": ("events",),
            "time_field": "occurred_at",
            "order_fields": ("occurred_at", "pk"),
            "columns": [
                "id",
                "event_type",
                "event_name",
                "version",
                "status",
                "priority",
                "actor_id",
                "content_type_id",
                "object_id",
                "data",
                "metadata",
                "occurred_at",
                "processed_at",
                "created_at",
            ],
        },
        "performance_samples": {
            "aliases": ("telemetry",),
            "staff_only": True,
            "time_field": "timestamp",
            "order_fields": ("timestamp", "pk"),
            "columns": [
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
            ],
        },
        "execution_violations": {
            "time_field": "timestamp",
            "order_fields": ("timestamp", "pk"),
            "columns": [
                "id",
                "user_id",
                "user_identifier",
                "violation_type",
                "details",
                "timestamp",
            ],
        },
        "sandbox_logs": {
            "time_field": "created_at",
            "order_fields": ("created_at", "pk"),
            "columns": [
                "id",
                "user_id",
                "command",
                "accepted",
                "feedback",
                "score_delta",
                "created_at",
            ],
        },
        "audit_events": {
            "staff_only": True,
            "time_field": "created_at",
            "order_fields": ("created_at", "pk"),
            "columns": [
                "id",
                "action",
                "resource_type",
                "resource_id",
                "actor_id",
                "correlation_id",
                "ip_address",
                "created_at",
            ],
        },
    }

    @classmethod
    def _canonical_key(cls, raw_key: str) -> str:
        for canonical, spec in cls._STREAM_SPECS.items():
            if raw_key == canonical or raw_key in spec.get("aliases", ()):
                return canonical
        return raw_key

    def _resolve_target(self, user, key: str):
        """Return ``(queryset, columns, time_field, order_fields)`` or a ``Response`` error."""
        canonical = self._canonical_key(key)
        spec = self._STREAM_SPECS.get(canonical)
        is_staff = bool(user.is_staff or user.is_superuser)

        if spec is None:
            try:
                dataset = datasets.get_dataset(canonical)
            except datasets.UnknownDataset:
                return Response(
                    {"error": "unknown_dataset", "dataset": key},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            return dataset.queryset(user), dataset.columns, "created_at", ("pk",)

        if spec.get("staff_only") and not is_staff:
            return Response(
                {"error": "forbidden", "detail": "Admin/staff privileges required."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if canonical == "domain_events":
            from apps.events.views import _visible_events_queryset

            qs = _visible_events_queryset(user)
        elif canonical == "performance_samples":
            from apps.core.models import PerformanceSample

            qs = PerformanceSample.objects.all()
        elif canonical == "execution_violations":
            from apps.sandbox.models import ExecutionViolationLog

            qs = (
                ExecutionViolationLog.objects.all()
                if is_staff
                else ExecutionViolationLog.objects.filter(user=user)
            )
        elif canonical == "sandbox_logs":
            from apps.sandbox.models import SandboxExecutionLog

            qs = (
                SandboxExecutionLog.objects.all()
                if is_staff
                else SandboxExecutionLog.objects.filter(user=user)
            )
        else:
            from apps.audit.models import AuditEvent

            qs = AuditEvent.objects.all()

        return qs, spec["columns"], spec["time_field"], spec["order_fields"]

    def get(self, request, dataset_key=None):
        from . import streaming

        key = (dataset_key or request.query_params.get("dataset") or "").strip().lower()
        if not key:
            return Response(
                {
                    "error": "missing_dataset",
                    "stream_datasets": list(self._STREAM_SPECS.keys())
                    + [d.key for d in datasets.all_datasets()],
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            export_format, chunk_size, since, until, after_pk = (
                streaming.parse_export_request_params(request, default_format="ndjson")
            )
        except ValueError as exc:
            return Response(
                {"error": "invalid_parameters", "detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        resolved = self._resolve_target(request.user, key)
        if isinstance(resolved, Response):
            return resolved
        queryset, columns, time_field, order_fields = resolved

        try:
            queryset = streaming.apply_stream_filters(
                queryset,
                time_field=time_field,
                since=since,
                until=until,
                after_pk=after_pk,
            )
        except ValueError as exc:
            return Response(
                {"error": "invalid_parameters", "detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        queryset = queryset.order_by(*order_fields)
        if columns:
            queryset = queryset.values(*columns)

        stamp = timezone.now().strftime("%Y%m%dT%H%M%SZ")
        return streaming.streaming_queryset_response(
            queryset,
            request=request,
            columns=columns,
            export_format=export_format,
            filename=f"{self._canonical_key(key)}_{stamp}.{export_format}",
            chunk_size=chunk_size,
            extra_metadata={"dataset": self._canonical_key(key)},
        )
