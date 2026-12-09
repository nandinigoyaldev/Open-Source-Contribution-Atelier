"""
Streaming chunked response handler for multi-gigabyte raw telemetry and event exports.

Features:
  * Generator-based lazy query evaluation using Django's ``.iterator(chunk_size=1000)``
    to keep Python memory flat regardless of dataset size.
  * Direct streaming as chunked ``text/csv`` or JSON Lines (``application/x-ndjson``)
    via Django's ``StreamingHttpResponse`` (with ASGI async iterator adaptation).
  * Multi-part download & resume support via RFC 9110 HTTP ``Range`` headers
    (``bytes=start-end``, ``bytes=start-``, ``bytes=-suffix``) returning ``206 Partial Content``
    or ``416 Range Not Satisfiable``.
  * Optional keyset cursor resume via ``after_pk`` for O(1)-seek continuation on very
    large exports.
  * Streaming SHA-256 checksum calculation appended as a final metadata line
    (and exposed on ``Trailer`` / ``response.streaming_checksum``).
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import re
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Iterator, Optional, Sequence, Tuple

from asgiref.sync import sync_to_async
from django.conf import settings
from django.core.handlers.asgi import ASGIRequest
from django.core.serializers.json import DjangoJSONEncoder
from django.db.models import QuerySet
from django.http import HttpResponse, JsonResponse, StreamingHttpResponse
from django.utils import timezone

from apps.data_exports.datasets import _csv_value

logger = logging.getLogger(__name__)

DEFAULT_STREAM_CHUNK_SIZE = 1000
DEFAULT_WRITE_BUFFER_BYTES = 64 * 1024
RANGE_HEADER_RE = re.compile(r"^bytes=(\d*)-(\d*)$", re.IGNORECASE)

STREAM_CONTENT_TYPES = {
    "csv": "text/csv; charset=utf-8",
    "ndjson": "application/x-ndjson; charset=utf-8",
    "jsonl": "application/x-ndjson; charset=utf-8",
}

SUPPORTED_STREAM_FORMATS = ("csv", "ndjson")


def normalize_stream_format(fmt: Optional[str]) -> str:
    """Normalize format alias (e.g. 'jsonl' -> 'ndjson')."""
    normalized = (fmt or "ndjson").strip().lower()
    if normalized == "jsonl":
        return "ndjson"
    return normalized


def default_chunk_size() -> int:
    return max(
        1,
        int(
            getattr(settings, "STREAMING_EXPORT_CHUNK_SIZE", DEFAULT_STREAM_CHUNK_SIZE)
        ),
    )


def parse_byte_range(
    range_header: Optional[str],
) -> Tuple[Optional[int], Optional[int], bool, bool]:
    """
    Parse an HTTP ``Range`` header.

    Returns ``(start, end, is_suffix, is_valid)``:
      * ``bytes=0-1023``   -> ``(0, 1023, False, True)``
      * ``bytes=1024-``    -> ``(1024, None, False, True)``
      * ``bytes=-512``     -> ``(None, 512, True, True)``  (last 512 bytes)
      * Invalid syntax     -> ``(None, None, False, False)``
    """
    if not range_header:
        return None, None, False, True

    match = RANGE_HEADER_RE.match(range_header.strip())
    if not match:
        return None, None, False, False

    raw_start, raw_end = match.group(1), match.group(2)
    if not raw_start and not raw_end:
        return None, None, False, False

    if raw_start:
        start = int(raw_start)
        end = int(raw_end) if raw_end else None
        if end is not None and end < start:
            return None, None, False, False
        return start, end, False, True

    # Suffix byte-range: bytes=-N
    suffix_len = int(raw_end)
    if suffix_len <= 0:
        return None, None, False, False
    return None, suffix_len, True, True


@dataclass
class StreamChecksumState:
    """
    Tracks incremental SHA-256 checksum, byte count, and row count for a streamed export.
    Attached to ``StreamingHttpResponse.streaming_checksum`` so callers or trailer-aware
    servers can read the finalized digest after iteration completes.
    """

    algorithm: str = "sha256"
    hexdigest: str = ""
    part_hexdigest: str = ""
    bytes_hashed: int = 0
    part_bytes_sent: int = 0
    rows_exported: int = 0
    range_start: Optional[int] = None
    range_end: Optional[int] = None
    finalized: bool = False
    trailing_headers: dict[str, str] = field(default_factory=dict)

    def finalize(
        self,
        *,
        full_digest: str,
        full_bytes: int,
        rows: int,
        part_digest: Optional[str] = None,
        part_bytes: Optional[int] = None,
        response: Optional[StreamingHttpResponse] = None,
    ) -> None:
        self.hexdigest = full_digest
        self.bytes_hashed = full_bytes
        self.rows_exported = rows
        self.part_hexdigest = part_digest if part_digest is not None else full_digest
        self.part_bytes_sent = part_bytes if part_bytes is not None else full_bytes
        self.finalized = True
        self.trailing_headers = {
            "X-Content-SHA256": self.hexdigest,
            "X-Part-SHA256": self.part_hexdigest,
            "X-Export-Byte-Count": str(self.bytes_hashed),
            "X-Export-Row-Count": str(self.rows_exported),
        }
        if response is not None:
            response.trailing_headers = dict(self.trailing_headers)  # type: ignore[attr-defined]


async def _iterate_async(chunks: Iterator[bytes]):
    """
    Adapt a synchronous byte-chunk generator for ASGI ``StreamingHttpResponse`` without
    materializing the stream in memory.
    """
    done = object()
    pull = sync_to_async(next, thread_sensitive=True)
    try:
        while (chunk := await pull(chunks, done)) is not done:
            yield chunk
    finally:
        close = getattr(chunks, "close", None)
        if callable(close):
            await sync_to_async(close, thread_sensitive=True)()


class _TextLineBuffer:
    """Write-only sink for ``csv.writer`` that returns each serialized row immediately."""

    def write(self, value: str) -> str:
        return value


def _extract_row_dict(
    item: Any,
    columns: Sequence[str],
    row_serializer: Optional[Callable[[Any], dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Convert a model instance, dict, or tuple into an ordered dict of exported columns."""
    if row_serializer is not None:
        return row_serializer(item)
    if isinstance(item, dict):
        return {col: item.get(col) for col in columns}
    if isinstance(item, (tuple, list)):
        return dict(zip(columns, item))
    return {col: getattr(item, col, None) for col in columns}


def _infer_columns(queryset: QuerySet) -> list[str]:
    """Infer concrete column attribute names (PK first) from a Django queryset's model."""
    model = getattr(queryset, "model", None)
    if model is None:
        return []
    pk_att = model._meta.pk.attname if model._meta.pk else "id"
    cols = [f.attname for f in model._meta.concrete_fields]
    return [pk_att] + [c for c in cols if c != pk_att]


def _ensure_deterministic_queryset(queryset: QuerySet) -> QuerySet:
    """
    Ensure deterministic ordering so multi-part ``Range`` resumes produce identical byte
    offsets across separate HTTP requests.
    """
    if queryset.ordered:
        return queryset
    model = getattr(queryset, "model", None)
    if model is not None and model._meta.pk is not None:
        return queryset.order_by(model._meta.pk.attname)
    return queryset.order_by("pk")


class StreamingTelemetryExportHandler:
    """
    Memory-bounded streaming export engine for multi-gigabyte telemetry & event datasets.

    Uses ``queryset.iterator(chunk_size=1000)`` to stream rows directly to HTTP clients as
    ``text/csv`` or ``application/x-ndjson``, supporting HTTP ``Range`` resume and
    trailing/final-line SHA-256 checksums.
    """

    def __init__(
        self,
        queryset: QuerySet,
        *,
        columns: Optional[Sequence[str]] = None,
        row_serializer: Optional[Callable[[Any], dict[str, Any]]] = None,
        export_format: str = "ndjson",
        filename: Optional[str] = None,
        chunk_size: Optional[int] = None,
        buffer_bytes: int = DEFAULT_WRITE_BUFFER_BYTES,
        include_checksum_metadata: bool = True,
        extra_metadata: Optional[dict[str, Any]] = None,
    ):
        self.queryset = _ensure_deterministic_queryset(queryset)
        self.columns = (
            list(columns) if columns is not None else _infer_columns(queryset)
        )
        self.row_serializer = row_serializer
        self.export_format = normalize_stream_format(export_format)
        if self.export_format not in SUPPORTED_STREAM_FORMATS:
            raise ValueError(
                f"Unsupported streaming export format: {export_format!r}. "
                f"Use one of: {', '.join(SUPPORTED_STREAM_FORMATS)}."
            )
        self.chunk_size = max(1, int(chunk_size or default_chunk_size()))
        self.buffer_bytes = max(1024, int(buffer_bytes))
        self.include_checksum_metadata = include_checksum_metadata
        self.extra_metadata = extra_metadata or {}
        stamp = timezone.now().strftime("%Y%m%dT%H%M%SZ")
        self.filename = filename or f"telemetry_export_{stamp}.{self.export_format}"

    @property
    def content_type(self) -> str:
        return STREAM_CONTENT_TYPES[self.export_format]

    def _iter_payload_chunks(
        self,
        checksum_state: StreamChecksumState,
        full_hasher: "hashlib._Hash",
        *,
        append_checksum_footer: bool,
    ) -> Iterator[bytes]:
        """
        Lazily iterate ``queryset.iterator(chunk_size=1000)``, serialize chunks into
        CSV or NDJSON UTF-8 bytes, update ``full_hasher`` across all payload bytes, and
        optionally emit a final SHA-256 checksum metadata line.
        """
        buf = bytearray()
        rows_exported = 0
        payload_bytes = 0

        if self.export_format == "csv":
            csv_writer = csv.writer(_TextLineBuffer(), lineterminator="\r\n")
            if self.columns:
                header_bytes = csv_writer.writerow(self.columns).encode("utf-8")
                buf.extend(header_bytes)
                full_hasher.update(header_bytes)
                payload_bytes += len(header_bytes)
        else:
            csv_writer = None

        for obj in self.queryset.iterator(chunk_size=self.chunk_size):
            row_dict = _extract_row_dict(obj, self.columns, self.row_serializer)
            if self.export_format == "csv" and csv_writer is not None:
                cols = self.columns or list(row_dict.keys())
                line = csv_writer.writerow([_csv_value(row_dict.get(c)) for c in cols])
                encoded = line.encode("utf-8")
            else:
                line = json.dumps(
                    row_dict,
                    cls=DjangoJSONEncoder,
                    separators=(",", ":"),
                    sort_keys=True,
                )
                encoded = (line + "\n").encode("utf-8")

            rows_exported += 1
            payload_bytes += len(encoded)
            full_hasher.update(encoded)
            buf.extend(encoded)

            if len(buf) >= self.buffer_bytes:
                yield bytes(buf)
                buf.clear()

        if buf:
            yield bytes(buf)
            buf.clear()

        full_digest = full_hasher.hexdigest()
        checksum_state.finalize(
            full_digest=full_digest,
            full_bytes=payload_bytes,
            rows=rows_exported,
        )

        if append_checksum_footer and self.include_checksum_metadata:
            footer = self._build_checksum_footer(
                full_digest=full_digest,
                rows_exported=rows_exported,
                payload_bytes=payload_bytes,
            )
            if footer:
                yield footer

    def _build_checksum_footer(
        self, *, full_digest: str, rows_exported: int, payload_bytes: int
    ) -> bytes:
        if self.export_format == "ndjson":
            meta = {
                "_meta": True,
                "type": "export_checksum",
                "algorithm": "sha256",
                "sha256": full_digest,
                "rows": rows_exported,
                "bytes": payload_bytes,
                "chunk_size": self.chunk_size,
                "completed_at": timezone.now().isoformat(),
            }
            if self.extra_metadata:
                meta["context"] = self.extra_metadata
            return (
                json.dumps(
                    meta, cls=DjangoJSONEncoder, separators=(",", ":"), sort_keys=True
                )
                + "\n"
            ).encode("utf-8")

        # CSV metadata trailer comment line
        return (
            f"# checksum algorithm=sha256 sha256={full_digest} "
            f"rows={rows_exported} bytes={payload_bytes}\r\n"
        ).encode("utf-8")

    def build_response(self, request=None) -> HttpResponse:
        """
        Build a ``StreamingHttpResponse`` (``200 OK`` or ``206 Partial Content`` if an HTTP
        ``Range`` header is provided). Returns ``416 Range Not Satisfiable`` when the range
        is invalid or starts past EOF.
        """
        range_header = None
        if request is not None:
            range_header = (
                request.headers.get("Range")
                if hasattr(request, "headers")
                else request.META.get("HTTP_RANGE")
            )

        start, end, is_suffix, is_valid = parse_byte_range(range_header)
        if not is_valid:
            resp = JsonResponse(
                {"error": "invalid_range", "detail": "Malformed HTTP Range header."},
                status=416,
            )
            resp["Content-Range"] = "bytes */*"
            return resp

        checksum_state = StreamChecksumState(range_start=start, range_end=end)
        full_hasher = hashlib.sha256()

        if range_header is None:
            return self._build_full_response(request, checksum_state, full_hasher)

        if is_suffix and end is not None:
            return self._build_suffix_range_response(
                request, checksum_state, full_hasher, suffix_len=end
            )

        return self._build_forward_range_response(
            request,
            checksum_state,
            full_hasher,
            start=start or 0,
            end=end,
        )

    def _apply_common_headers(
        self,
        response: StreamingHttpResponse,
        checksum_state: StreamChecksumState,
    ) -> None:
        response["Content-Disposition"] = f'attachment; filename="{self.filename}"'
        response["Accept-Ranges"] = "bytes"
        response["X-Accel-Buffering"] = "no"
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        response["X-Stream-Chunk-Size"] = str(self.chunk_size)
        response["Trailer"] = (
            "X-Content-SHA256, X-Part-SHA256, X-Export-Byte-Count, X-Export-Row-Count"
        )
        response.streaming_checksum = checksum_state  # type: ignore[attr-defined]
        response.trailing_headers = {}  # type: ignore[attr-defined]

    def _wrap_for_request(self, request, sync_gen: Iterator[bytes]) -> Iterable[bytes]:
        if request is not None:
            raw_req = getattr(request, "_request", request)
            if isinstance(raw_req, ASGIRequest):
                return _iterate_async(sync_gen)  # type: ignore[return-value]
        return sync_gen

    def _build_full_response(
        self,
        request,
        checksum_state: StreamChecksumState,
        full_hasher: "hashlib._Hash",
    ) -> StreamingHttpResponse:
        include_footer = self._should_include_footer(request, default=True)
        holder: dict[str, Optional[StreamingHttpResponse]] = {"resp": None}

        def stream() -> Iterator[bytes]:
            for chunk in self._iter_payload_chunks(
                checksum_state,
                full_hasher,
                append_checksum_footer=include_footer,
            ):
                yield chunk
            if holder["resp"] is not None:
                holder["resp"].trailing_headers = dict(checksum_state.trailing_headers)  # type: ignore[attr-defined]

        response = StreamingHttpResponse(
            self._wrap_for_request(request, stream()),
            status=200,
            content_type=self.content_type,
        )
        holder["resp"] = response
        self._apply_common_headers(response, checksum_state)
        return response

    def _build_forward_range_response(
        self,
        request,
        checksum_state: StreamChecksumState,
        full_hasher: "hashlib._Hash",
        *,
        start: int,
        end: Optional[int],
    ) -> HttpResponse:
        # When resuming an open-ended range (bytes=start-), append the checksum footer at
        # EOF if enabled so the resumed byte stream matches a complete download.
        include_footer = self._should_include_footer(request, default=(end is None))
        part_hasher = hashlib.sha256()
        raw_stream = self._iter_payload_chunks(
            checksum_state,
            full_hasher,
            append_checksum_footer=include_footer,
        )

        # Preflight advance to validate that `start` lies within the stream before sending 206
        offset = 0
        part_bytes = 0
        first_slice: Optional[bytes] = None
        eof_during_preflight = False

        try:
            for chunk in raw_stream:
                chunk_len = len(chunk)
                chunk_end = offset + chunk_len - 1
                if chunk_end < start:
                    offset += chunk_len
                    continue

                slice_begin = max(0, start - offset)
                if end is not None:
                    slice_end_excl = min(chunk_len, end - offset + 1)
                else:
                    slice_end_excl = chunk_len

                first_slice = chunk[slice_begin:slice_end_excl]
                offset += chunk_len
                if first_slice:
                    break
            else:
                eof_during_preflight = True
        except Exception:
            raw_stream.close()
            raise

        if eof_during_preflight or not first_slice:
            raw_stream.close()
            total_bytes = offset
            resp = JsonResponse(
                {
                    "error": "range_not_satisfiable",
                    "detail": f"Requested byte offset {start} exceeds stream size {total_bytes}.",
                },
                status=416,
            )
            resp["Content-Range"] = f"bytes */{total_bytes}"
            return resp

        holder: dict[str, Optional[StreamingHttpResponse]] = {"resp": None}

        def range_stream() -> Iterator[bytes]:
            nonlocal offset, part_bytes
            try:
                if first_slice:
                    part_hasher.update(first_slice)
                    part_bytes += len(first_slice)
                    yield first_slice

                if end is not None and offset > end:
                    checksum_state.finalize(
                        full_digest=checksum_state.hexdigest or full_hasher.hexdigest(),
                        full_bytes=checksum_state.bytes_hashed or offset,
                        rows=checksum_state.rows_exported,
                        part_digest=part_hasher.hexdigest(),
                        part_bytes=part_bytes,
                        response=holder["resp"],
                    )
                    return

                for chunk in raw_stream:
                    chunk_len = len(chunk)
                    if end is not None:
                        if offset > end:
                            break
                        slice_end_excl = min(chunk_len, end - offset + 1)
                        out = chunk[:slice_end_excl]
                    else:
                        out = chunk
                    offset += chunk_len
                    if out:
                        part_hasher.update(out)
                        part_bytes += len(out)
                        yield out
                    if end is not None and offset > end:
                        break

                checksum_state.finalize(
                    full_digest=checksum_state.hexdigest or full_hasher.hexdigest(),
                    full_bytes=checksum_state.bytes_hashed or offset,
                    rows=checksum_state.rows_exported,
                    part_digest=part_hasher.hexdigest(),
                    part_bytes=part_bytes,
                    response=holder["resp"],
                )
            finally:
                raw_stream.close()

        response = StreamingHttpResponse(
            self._wrap_for_request(request, range_stream()),
            status=206,
            content_type=self.content_type,
        )
        holder["resp"] = response
        self._apply_common_headers(response, checksum_state)
        if end is not None:
            # Only declare Content-Length when preflight already observed bytes past `end`,
            # guaranteeing the range will not stop early at EOF.
            if offset > end:
                response["Content-Range"] = f"bytes {start}-{end}/*"
                response["Content-Length"] = str(end - start + 1)
            else:
                response["Content-Range"] = f"bytes {start}-{end}/*"
        else:
            response["Content-Range"] = f"bytes {start}-/*"
        response["X-Resume-Offset"] = str(start)
        return response

    def _build_suffix_range_response(
        self,
        request,
        checksum_state: StreamChecksumState,
        full_hasher: "hashlib._Hash",
        *,
        suffix_len: int,
    ) -> HttpResponse:
        """
        Handle ``Range: bytes=-N`` in bounded O(N) memory using a rolling tail deque.
        """
        include_footer = self._should_include_footer(request, default=True)
        tail = deque(maxlen=suffix_len)
        total_len = 0

        for chunk in self._iter_payload_chunks(
            checksum_state,
            full_hasher,
            append_checksum_footer=include_footer,
        ):
            total_len += len(chunk)
            # Only retain at most the last `suffix_len` bytes in memory
            tail.extend(chunk[-suffix_len:])

        if total_len == 0:
            resp = JsonResponse(
                {"error": "range_not_satisfiable", "detail": "Export stream is empty."},
                status=416,
            )
            resp["Content-Range"] = "bytes */0"
            return resp

        payload = bytes(tail)
        actual_len = len(payload)
        start = max(0, total_len - actual_len)
        end = total_len - 1
        part_digest = hashlib.sha256(payload).hexdigest()

        def suffix_stream() -> Iterator[bytes]:
            for pos in range(0, actual_len, self.buffer_bytes):
                yield payload[pos : pos + self.buffer_bytes]

        response = StreamingHttpResponse(
            self._wrap_for_request(request, suffix_stream()),
            status=206,
            content_type=self.content_type,
        )
        self._apply_common_headers(response, checksum_state)
        checksum_state.range_start = start
        checksum_state.range_end = end
        checksum_state.finalize(
            full_digest=checksum_state.hexdigest,
            full_bytes=checksum_state.bytes_hashed,
            rows=checksum_state.rows_exported,
            part_digest=part_digest,
            part_bytes=actual_len,
            response=response,
        )
        response["Content-Range"] = f"bytes {start}-{end}/{total_len}"
        response["Content-Length"] = str(actual_len)
        response["X-Content-SHA256"] = checksum_state.hexdigest
        response["X-Part-SHA256"] = part_digest
        return response

    @staticmethod
    def _should_include_footer(request, *, default: bool) -> bool:
        if request is None:
            return default
        qp = getattr(request, "query_params", None) or getattr(request, "GET", None)
        if not qp:
            return default
        raw = qp.get("checksum_footer")
        if raw is None:
            return default
        return str(raw).strip().lower() not in ("0", "false", "no", "off")


def parse_export_request_params(
    request,
    *,
    default_format: str = "ndjson",
) -> Tuple[str, int, Optional[str], Optional[str], Optional[str]]:
    """
    Extract normalized ``(export_format, chunk_size, since, until, after_pk)`` from request
    query parameters. Raises ``ValueError`` with a user-safe message on invalid input.
    """
    qp = getattr(request, "query_params", None) or getattr(request, "GET", {})
    raw_fmt = qp.get("export_format") or qp.get("format") or default_format
    export_format = normalize_stream_format(raw_fmt)
    if export_format not in SUPPORTED_STREAM_FORMATS:
        raise ValueError(
            f"Unsupported format {raw_fmt!r}. Supported formats: {', '.join(SUPPORTED_STREAM_FORMATS)}."
        )

    raw_chunk = qp.get("chunk_size")
    if raw_chunk is not None:
        try:
            chunk_size = int(raw_chunk)
        except (TypeError, ValueError):
            raise ValueError("chunk_size must be a positive integer.") from None
        if chunk_size < 1 or chunk_size > 5000:
            raise ValueError("chunk_size must be between 1 and 5000.")
    else:
        chunk_size = default_chunk_size()

    since = qp.get("since")
    until = qp.get("until")
    after_pk = qp.get("after_pk") or qp.get("after_id")
    return export_format, chunk_size, since, until, after_pk


def _parse_iso_dt(raw: str, field_name: str):
    from django.utils.dateparse import parse_date, parse_datetime

    dt = parse_datetime(raw)
    if dt is None:
        d = parse_date(raw)
        if d is None:
            raise ValueError(f"Invalid ISO-8601 timestamp for {field_name!r}.")
        from datetime import datetime, time

        dt = datetime.combine(d, time.min)
    if getattr(settings, "USE_TZ", True) and timezone.is_naive(dt):
        dt = timezone.make_aware(dt, timezone.get_current_timezone())
    return dt


def apply_stream_filters(
    queryset: QuerySet,
    *,
    time_field: str = "created_at",
    since: Optional[str] = None,
    until: Optional[str] = None,
    after_pk: Optional[str] = None,
) -> QuerySet:
    """Apply time-window and keyset cursor resume filters to a streaming export queryset."""
    if since:
        queryset = queryset.filter(
            **{f"{time_field}__gte": _parse_iso_dt(since, "since")}
        )
    if until:
        queryset = queryset.filter(
            **{f"{time_field}__lte": _parse_iso_dt(until, "until")}
        )
    if after_pk:
        pk_field = queryset.model._meta.pk
        if pk_field is not None and pk_field.get_internal_type() == "UUIDField":
            import uuid

            try:
                cursor_val: Any = uuid.UUID(str(after_pk))
            except ValueError:
                raise ValueError(
                    "after_pk must be a valid UUID for this dataset."
                ) from None
        else:
            try:
                cursor_val = int(after_pk)
            except (TypeError, ValueError):
                raise ValueError("after_pk must be a valid integer ID.") from None
        queryset = queryset.filter(pk__gt=cursor_val)
    return queryset


def streaming_queryset_response(
    queryset: QuerySet,
    *,
    request=None,
    columns: Optional[Sequence[str]] = None,
    row_serializer: Optional[Callable[[Any], dict[str, Any]]] = None,
    export_format: str = "ndjson",
    filename: Optional[str] = None,
    chunk_size: Optional[int] = None,
    include_checksum_metadata: bool = True,
    extra_metadata: Optional[dict[str, Any]] = None,
) -> HttpResponse:
    """Convenience helper returning a configured ``StreamingHttpResponse`` (or 416)."""
    handler = StreamingTelemetryExportHandler(
        queryset,
        columns=columns,
        row_serializer=row_serializer,
        export_format=export_format,
        filename=filename,
        chunk_size=chunk_size,
        include_checksum_metadata=include_checksum_metadata,
        extra_metadata=extra_metadata,
    )
    return handler.build_response(request)
