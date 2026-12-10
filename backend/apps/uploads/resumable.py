# pyright: reportAttributeAccessIssue=false, reportArgumentType=false, reportGeneralTypeIssues=false
"""
Resumable, offset-tracked chunked uploads (issue #3749).

Flow:

* ``POST   resumable/``                 create a session; the response carries ``next_offset``
* ``GET    resumable/<id>/``            session state; after an interruption, resume from ``next_offset``
* ``PATCH  resumable/<id>/``            append one chunk (raw body, ``Upload-Offset`` + ``X-Chunk-SHA256``)
* ``POST   resumable/<id>/finalize/``   verify, validate and hand over to the quarantine/scan pipeline
* ``DELETE resumable/<id>/``            abort and delete the temporary data

Chunks are appended strictly in order to one temporary file under the quarantine root (outside
``MEDIA_ROOT``). ``ResumableUpload.received_offset`` is the only record of how many bytes are
stored: bytes on disk past it (a crash between the write and the database commit) are cut off
before the next append. Re-sending a chunk that was already stored is answered with the current
state, so a client that lost a response can simply retry.

Finalising never trusts the client: the validators the other upload paths use run on the
assembled file, and the file is then queued for the normal virus scan as an ``UploadSession``.
Abandoned sessions are expired by ``tasks.expire_resumable_uploads`` (Django-Q schedule).
"""

from __future__ import annotations

import hashlib
import os
import re
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Optional

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework import permissions, status, views
from rest_framework.request import Request
from rest_framework.response import Response

from .models import ResumableUpload, UploadSession
from .tasks import enqueue_upload_scan
from .validators import (
    sanitize_svg_file,
    validate_declared_size,
    validate_file,
    validate_filename_extensions,
)

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_HASH_BLOCK = 1024 * 1024

# --------------------------------------------------------------------------- settings


def default_chunk_size() -> int:
    return int(getattr(settings, "UPLOAD_RESUMABLE_CHUNK_SIZE", 5 * 1024 * 1024))


def max_chunk_size() -> int:
    return int(getattr(settings, "UPLOAD_RESUMABLE_MAX_CHUNK_SIZE", 8 * 1024 * 1024))


def session_ttl() -> timedelta:
    return timedelta(hours=int(getattr(settings, "UPLOAD_RESUMABLE_TTL_HOURS", 24)))


def max_active_sessions() -> int:
    return int(getattr(settings, "UPLOAD_RESUMABLE_MAX_ACTIVE_PER_USER", 10))


def quarantine_root() -> Path:
    return Path(
        getattr(settings, "UPLOAD_QUARANTINE_ROOT", settings.BASE_DIR / "quarantine")
    )


# --------------------------------------------------------------------------- storage


def temp_path(upload: ResumableUpload) -> Path:
    """The single temporary file the chunks of one session are appended to."""
    return quarantine_root() / "resumable" / f"{upload.pk}.part"


def remove_temp_data(upload: ResumableUpload) -> bool:
    """Delete a session's temporary file. Safe to repeat; True when a file was removed."""
    try:
        temp_path(upload).unlink()
    except FileNotFoundError:
        return False
    return True


def _stored_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0


def _sha256_of_file(path: Path, start: int = 0, length: Optional[int] = None) -> str:
    digest = hashlib.sha256()
    remaining = length
    with path.open("rb") as handle:
        handle.seek(start)
        while remaining is None or remaining > 0:
            size = _HASH_BLOCK if remaining is None else min(_HASH_BLOCK, remaining)
            block = handle.read(size)
            if not block:
                break
            digest.update(block)
            if remaining is not None:
                remaining -= len(block)
    return digest.hexdigest()


def _write_at(path: Path, offset: int, data: bytes) -> None:
    """Write ``data`` at ``offset``, dropping anything stored past ``offset`` first."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("r+b" if path.exists() else "wb") as handle:
        handle.truncate(offset)
        handle.seek(offset)
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


# --------------------------------------------------------------------------- responses


def _effective_status(upload: ResumableUpload) -> str:
    """Report a session past its deadline as expired even before the sweep task ran."""
    if (
        upload.status == ResumableUpload.Status.IN_PROGRESS
        and upload.expires_at <= timezone.now()
    ):
        return ResumableUpload.Status.EXPIRED
    return str(upload.status)


def _state(upload: ResumableUpload) -> dict:
    final = upload.final_upload
    return {
        "session_id": str(upload.pk),
        "filename": upload.filename,
        "upload_type": upload.upload_type,
        "status": _effective_status(upload),
        "total_size": upload.total_size,
        "chunk_size": upload.chunk_size,
        "next_offset": upload.received_offset,
        "complete": upload.received_offset >= upload.total_size,
        "expires_at": upload.expires_at.isoformat(),
        "error": upload.error_message,
        "final_upload_id": str(final.pk) if final else None,
    }


def _offset_headers(upload: ResumableUpload) -> dict:
    return {"Upload-Offset": str(upload.received_offset), "Cache-Control": "no-store"}


def _ok(upload: ResumableUpload, http_status: int = status.HTTP_200_OK, **extra):
    return Response(
        {**_state(upload), **extra}, status=http_status, headers=_offset_headers(upload)
    )


def _error(
    code: str,
    message: str,
    http_status: int,
    upload: Optional[ResumableUpload] = None,
    **extra,
) -> Response:
    body = {"error": message, "code": code, **extra}
    headers = {}
    if upload is not None:
        body["next_offset"] = upload.received_offset
        headers = _offset_headers(upload)
    return Response(body, status=http_status, headers=headers)


def _not_found() -> Response:
    return _error("not_found", "Upload session not found", status.HTTP_404_NOT_FOUND)


def _not_accepting(upload: ResumableUpload) -> Response:
    """Answer for a session that can no longer take chunks or be finalised."""
    state = _effective_status(upload)
    if state == ResumableUpload.Status.EXPIRED:
        return _error(
            "expired",
            "Upload session expired; start a new upload",
            status.HTTP_410_GONE,
            upload,
        )
    if state == ResumableUpload.Status.FAILED:
        return _error(
            "failed",
            upload.error_message or "Upload session failed; start a new upload",
            status.HTTP_410_GONE,
            upload,
        )
    return _error(
        "already_finalized",
        "Upload session was already finalised",
        status.HTTP_409_CONFLICT,
        upload,
        final_upload_id=_state(upload)["final_upload_id"],
    )


def _fail(
    upload: ResumableUpload,
    code: str,
    message: str,
    http_status: int = status.HTTP_400_BAD_REQUEST,
) -> Response:
    """Mark the session failed, delete its data and report why."""
    remove_temp_data(upload)
    upload.status = ResumableUpload.Status.FAILED
    upload.error_message = message[:500]
    upload.save(update_fields=["status", "error_message", "updated_at"])
    return _error(code, message, http_status)


# --------------------------------------------------------------------------- request parsing


def _non_negative_int(raw) -> Optional[int]:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None


def _read_chunk(request: Request, limit: int) -> Optional[bytes]:
    """The raw request body, at most ``limit`` bytes. None when the body is longer."""
    declared = _non_negative_int(request.META.get("CONTENT_LENGTH"))
    if declared is not None and declared > limit:
        return None
    stream = request.stream
    if stream is None:  # DRF gives no stream for an empty body
        return b""
    data = stream.read(limit + 1)
    return None if len(data) > limit else data


def _get_owned(
    request: Request, session_id, lock: bool = False
) -> Optional[ResumableUpload]:
    """The caller's own session; someone else's id looks exactly like a missing one."""
    queryset = ResumableUpload.objects.filter(pk=session_id, user=request.user)
    if lock:
        queryset = queryset.select_for_update()
    return queryset.first()


# --------------------------------------------------------------------------- views


class ResumableUploadCreateView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request: Request) -> Response:
        filename = Path(str(request.data.get("filename", ""))).name
        upload_type = request.data.get("upload_type", UploadSession.UploadType.PROJECT)
        checksum = str(request.data.get("sha256") or "").strip().lower()

        if not filename or request.data.get("total_size") is None:
            return _error(
                "invalid_request",
                "Missing required fields: filename, total_size",
                status.HTTP_400_BAD_REQUEST,
            )
        if upload_type not in UploadSession.UploadType.values:
            return _error(
                "invalid_request", "Invalid upload type", status.HTTP_400_BAD_REQUEST
            )
        if checksum and not SHA256_RE.match(checksum):
            return _error(
                "invalid_request",
                "sha256 must be a 64 character hex digest",
                status.HTTP_400_BAD_REQUEST,
            )

        total_size = _non_negative_int(request.data.get("total_size"))
        chunk_size = _non_negative_int(
            request.data.get("chunk_size") or default_chunk_size()
        )
        if total_size is None or not chunk_size:
            return _error(
                "invalid_request",
                "total_size and chunk_size must be positive integers",
                status.HTTP_400_BAD_REQUEST,
            )
        if chunk_size > max_chunk_size():
            return _error(
                "chunk_size_too_large",
                f"chunk_size must not exceed {max_chunk_size()} bytes",
                status.HTTP_400_BAD_REQUEST,
                max_chunk_size=max_chunk_size(),
            )
        try:
            validate_filename_extensions(filename)
            validate_declared_size(total_size, upload_type)
        except ValidationError as exc:
            return _error(
                "invalid_request", exc.messages[0], status.HTTP_400_BAD_REQUEST
            )

        now = timezone.now()
        active = ResumableUpload.objects.filter(
            user=request.user,
            status=ResumableUpload.Status.IN_PROGRESS,
            expires_at__gt=now,
        ).count()
        if active >= max_active_sessions():
            return _error(
                "too_many_sessions",
                "Too many unfinished uploads; finish or abort one first",
                status.HTTP_429_TOO_MANY_REQUESTS,
            )

        from .views import sanitize_filename_ascii

        upload = ResumableUpload.objects.create(
            user=request.user,
            filename=sanitize_filename_ascii(filename),
            upload_type=upload_type,
            total_size=total_size,
            chunk_size=chunk_size,
            checksum_sha256=checksum,
            expires_at=now + session_ttl(),
        )
        return _ok(upload, status.HTTP_201_CREATED)


class ResumableUploadDetailView(views.APIView):
    """GET the session state, PATCH one chunk, DELETE to abort."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request: Request, session_id) -> Response:
        upload = _get_owned(request, session_id)
        if upload is None:
            return _not_found()
        return _ok(upload)

    def delete(self, request: Request, session_id) -> Response:
        with transaction.atomic():
            upload = _get_owned(request, session_id, lock=True)
            if upload is None:
                return _not_found()
            if upload.status == ResumableUpload.Status.COMPLETED:
                return _not_accepting(upload)
            remove_temp_data(upload)
            upload.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    def patch(self, request: Request, session_id) -> Response:
        offset = _non_negative_int(request.headers.get("Upload-Offset"))
        checksum = (request.headers.get("X-Chunk-SHA256") or "").strip().lower()
        if offset is None:
            return _error(
                "invalid_offset",
                "Provide a non-negative integer Upload-Offset header",
                status.HTTP_400_BAD_REQUEST,
            )
        if not SHA256_RE.match(checksum):
            return _error(
                "missing_checksum",
                "Provide the SHA-256 hex digest of this chunk in the X-Chunk-SHA256 header",
                status.HTTP_400_BAD_REQUEST,
            )

        # Read and verify the body before taking the row lock: a slow client on a bad
        # connection must not hold a database lock while its bytes trickle in.
        upload = _get_owned(request, session_id)
        if upload is None:
            return _not_found()
        data = _read_chunk(request, min(upload.chunk_size, max_chunk_size()))
        if data is None:
            return _error(
                "chunk_too_large",
                f"Chunk exceeds the session chunk size of {upload.chunk_size} bytes",
                status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                upload,
                chunk_size=upload.chunk_size,
            )
        if not data:
            return _error(
                "empty_chunk", "Chunk body is empty", status.HTTP_400_BAD_REQUEST
            )
        if hashlib.sha256(data).hexdigest() != checksum:
            # Nothing is stored: the client resends the same chunk.
            return _error(
                "checksum_mismatch",
                "Chunk SHA-256 does not match the X-Chunk-SHA256 header; resend the chunk",
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                upload,
            )

        with transaction.atomic():
            upload = _get_owned(request, session_id, lock=True)
            if upload is None:
                return _not_found()
            return self._append(upload, offset, data, checksum)

    def _append(
        self, upload: ResumableUpload, offset: int, data: bytes, checksum: str
    ) -> Response:
        if _effective_status(upload) != ResumableUpload.Status.IN_PROGRESS:
            return _not_accepting(upload)

        path = temp_path(upload)
        received = upload.received_offset
        if _stored_size(path) < received:
            # Committed bytes are gone (disk cleaned, another host): never zero-fill them.
            return _fail(
                upload,
                "data_lost",
                "Temporary upload data was lost; start a new upload",
                status.HTTP_410_GONE,
            )

        end = offset + len(data)
        if offset < received:
            # A chunk sent again after a lost response: fine when the bytes are identical.
            if end <= received and _sha256_of_file(path, offset, len(data)) == checksum:
                return _ok(upload, duplicate=True)
            return _error(
                "chunk_conflict",
                "Different data was already received at this offset",
                status.HTTP_409_CONFLICT,
                upload,
            )
        if offset > received:
            return _error(
                "offset_mismatch",
                "Chunk does not start at the next expected offset",
                status.HTTP_409_CONFLICT,
                upload,
            )
        if end > upload.total_size:
            return _error(
                "exceeds_total_size",
                "Chunk would exceed the declared total size",
                status.HTTP_400_BAD_REQUEST,
                upload,
            )

        _write_at(path, received, data)
        upload.received_offset = end
        upload.expires_at = timezone.now() + session_ttl()
        upload.save(update_fields=["received_offset", "expires_at", "updated_at"])
        return _ok(upload)


class ResumableUploadFinalizeView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request: Request, session_id) -> Response:
        with transaction.atomic():
            upload = _get_owned(request, session_id, lock=True)
            if upload is None:
                return _not_found()
            if upload.status == ResumableUpload.Status.COMPLETED:
                # A retried finalise after a lost response gets the same answer.
                return _ok(upload, message="Upload already finalised")
            result = self._finalize(upload)
        if isinstance(result, Response):
            return result

        enqueue_upload_scan(str(result.pk))
        return _ok(
            upload,
            status.HTTP_202_ACCEPTED,
            message="File is being scanned...",
            upload_id=str(result.pk),
            scan_status=result.status,
        )

    def _finalize(self, upload: ResumableUpload):
        if _effective_status(upload) != ResumableUpload.Status.IN_PROGRESS:
            return _not_accepting(upload)
        if upload.received_offset != upload.total_size:
            return _error(
                "incomplete",
                "Not all bytes have been received yet",
                status.HTTP_409_CONFLICT,
                upload,
                total_size=upload.total_size,
            )

        path = temp_path(upload)
        stored = _stored_size(path)
        if stored < upload.total_size:
            return _fail(
                upload,
                "data_lost",
                "Temporary upload data was lost; start a new upload",
                status.HTTP_410_GONE,
            )
        if stored > upload.total_size:
            # Uncommitted leftovers past the end are never part of the file.
            with path.open("r+b") as handle:
                handle.truncate(upload.total_size)

        if upload.checksum_sha256 and _sha256_of_file(path) != upload.checksum_sha256:
            return _fail(
                upload,
                "checksum_mismatch",
                "SHA-256 of the assembled file does not match the declared sha256",
                status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        # Same checks as the other upload paths, then quarantine and virus scan.
        root = quarantine_root()
        root.mkdir(parents=True, exist_ok=True)
        quarantine_path = root / f"{uuid.uuid4()}_{upload.filename}"
        os.replace(path, quarantine_path)
        try:
            detected_type, mime_type = validate_file(
                quarantine_path, upload.filename, upload.upload_type
            )
            if detected_type == "svg":
                sanitize_svg_file(quarantine_path)
        except (ValidationError, FileNotFoundError) as exc:
            quarantine_path.unlink(missing_ok=True)
            message = exc.messages[0] if isinstance(exc, ValidationError) else str(exc)
            return _fail(upload, "validation_failed", message)

        final = UploadSession.objects.create(
            user=upload.user,
            filename=upload.filename,
            upload_type=upload.upload_type,
            total_size=upload.total_size,
            total_chunks=1,
            uploaded_chunks=[0],
            status=UploadSession.Status.QUARANTINED,
            detected_mime_type=mime_type,
            quarantine_path=str(quarantine_path),
            scan_message="File is being scanned...",
        )
        upload.status = ResumableUpload.Status.COMPLETED
        upload.final_upload = final
        upload.error_message = ""
        upload.save(
            update_fields=["status", "final_upload", "error_message", "updated_at"]
        )
        return final
