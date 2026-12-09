"""
Dead-letter queue (DLQ) payload sanitization and replay utilities for failed Celery tasks.
"""

from __future__ import annotations

import json
import logging
import re
import traceback as tb_module
from typing import Any, Optional

from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone

from apps.monitoring.utils.redaction import REDACTED_STR, redact_data

logger = logging.getLogger(__name__)

_INLINE_SECRET_PATTERNS = (
    (
        re.compile(
            r'((?:password|passwd|secret|token|api[_-]?key|access[_-]?token|refresh[_-]?token|auth[_-]?token|private[_-]?key|client[_-]?secret)\s*[:=]\s*["\']?)[^\s"\'&,}]+(["\']?)',
            re.IGNORECASE,
        ),
        rf"\1{REDACTED_STR}\2",
    ),
    (
        re.compile(r"(Bearer|Basic)\s+[A-Za-z0-9\-\._~\+\/]+=*", re.IGNORECASE),
        rf"\1 {REDACTED_STR}",
    ),
    (
        re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{5,}\b"),
        REDACTED_STR,
    ),
    (
        re.compile(
            r"\b(?:sk_live|sk_test|rk_live|ghp|gho|xoxb|xoxp)_[A-Za-z0-9]{10,}\b"
        ),
        REDACTED_STR,
    ),
)


def scrub_sensitive_text(text: Any) -> str:
    """Scrub inline credentials, bearer tokens, and JWTs from free-form text."""
    if text is None:
        return ""
    cleaned = str(text)
    for pattern, replacement in _INLINE_SECRET_PATTERNS:
        cleaned = pattern.sub(replacement, cleaned)
    return cleaned


def sanitize_value(value: Any) -> Any:
    """
    Recursively redact sensitive dict keys (via ``redact_data``) and scrub inline
    secrets from strings, returning JSON-serializable primitives.
    """
    redacted = redact_data(value)
    if isinstance(redacted, dict):
        return {str(k): sanitize_value(v) for k, v in redacted.items()}
    if isinstance(redacted, (list, tuple)):
        return [sanitize_value(item) for item in redacted]
    if isinstance(redacted, str):
        return scrub_sensitive_text(redacted)
    if isinstance(redacted, bytes):
        return scrub_sensitive_text(redacted.decode("utf-8", errors="replace"))
    return redacted


def sanitize_task_payload(
    args: Any = None, kwargs: Any = None
) -> tuple[list[Any], dict[str, Any]]:
    """
    Sanitize and JSON-normalize Celery ``args`` and ``kwargs`` before storing in
    ``FailedTaskLedger``.
    """
    raw_args = (
        list(args)
        if isinstance(args, (list, tuple))
        else ([] if args is None else [args])
    )
    raw_kwargs = dict(kwargs) if isinstance(kwargs, dict) else {}

    clean_args = sanitize_value(raw_args)
    clean_kwargs = sanitize_value(raw_kwargs)

    # Round-trip through DjangoJSONEncoder to guarantee JSONField compatibility.
    serialized_args = json.loads(
        json.dumps(clean_args, cls=DjangoJSONEncoder, default=str)
    )
    serialized_kwargs = json.loads(
        json.dumps(clean_kwargs, cls=DjangoJSONEncoder, default=str)
    )
    return serialized_args, serialized_kwargs


def format_sanitized_traceback(exception: Any = None, einfo: Any = None) -> str:
    """Format and sanitize an exception traceback string."""
    raw_tb = ""
    if einfo is not None and getattr(einfo, "traceback", None):
        raw_tb = str(einfo.traceback)
    elif exception is not None:
        raw_tb = "".join(
            tb_module.format_exception(
                type(exception), exception, getattr(exception, "__traceback__", None)
            )
        )
    return scrub_sensitive_text(raw_tb)[:16000]


def record_dead_letter_task(
    *,
    task_id: str,
    task_name: str,
    args: Any = None,
    kwargs: Any = None,
    exception: Any = None,
    einfo: Any = None,
    retry_count: int = 0,
    max_retries: int = 0,
    correlation_id: str = "",
):
    """Persist an exhausted Celery task failure into ``FailedTaskLedger``."""
    from apps.core.models import FailedTaskLedger

    safe_args, safe_kwargs = sanitize_task_payload(args, kwargs)
    exc_type = type(exception).__name__ if exception is not None else "TaskFailure"
    exc_msg = scrub_sensitive_text(str(exception) if exception is not None else "")[
        :4000
    ]
    safe_tb = format_sanitized_traceback(exception=exception, einfo=einfo)

    entry, _ = FailedTaskLedger.objects.update_or_create(
        task_id=str(task_id),
        defaults={
            "task_name": str(task_name or "unknown")[:255],
            "args": safe_args,
            "kwargs": safe_kwargs,
            "exception_type": exc_type[:255],
            "exception_message": exc_msg,
            "traceback": safe_tb,
            "retry_count": max(0, int(retry_count or 0)),
            "max_retries": max(0, int(max_retries or 0)),
            "status": FailedTaskLedger.STATUS_DEAD,
            "correlation_id": str(correlation_id or "")[:255],
            "failed_at": timezone.now(),
        },
    )
    return entry


def resolve_celery_task(task_name: str):
    """Look up a registered Celery task by name, importing dotted path if needed."""
    try:
        from celery import current_app

        task = current_app.tasks.get(task_name)
        if task is not None:
            return task
    except Exception:
        pass

    if "." in task_name:
        import importlib

        module_path, attr_name = task_name.rsplit(".", 1)
        try:
            module = importlib.import_module(module_path)
            candidate = getattr(module, attr_name, None)
            if candidate is not None and hasattr(candidate, "apply_async"):
                return candidate
        except Exception:
            pass
    return None


def replay_dead_letter_entry(
    entry,
    *,
    override_args: Optional[list[Any]] = None,
    override_kwargs: Optional[dict[str, Any]] = None,
) -> tuple[bool, str, Optional[str]]:
    """
    Re-enqueue a ``FailedTaskLedger`` entry onto Celery.

    Returns ``(success, message, new_task_id)``.
    """
    from apps.core.models import FailedTaskLedger

    task = resolve_celery_task(entry.task_name)
    if task is None:
        return False, f"Task '{entry.task_name}' is not registered in Celery.", None

    replay_args = override_args if override_args is not None else (entry.args or [])
    replay_kwargs = (
        override_kwargs if override_kwargs is not None else (entry.kwargs or {})
    )

    async_result = task.apply_async(args=list(replay_args), kwargs=dict(replay_kwargs))
    new_task_id = str(getattr(async_result, "id", "") or "")

    entry.status = FailedTaskLedger.STATUS_REPLAYED
    entry.replayed_count += 1
    entry.last_replayed_at = timezone.now()
    entry.replayed_task_id = new_task_id
    entry.save(
        update_fields=[
            "status",
            "replayed_count",
            "last_replayed_at",
            "replayed_task_id",
            "updated_at",
        ]
    )
    return True, "Task replayed successfully.", new_task_id
