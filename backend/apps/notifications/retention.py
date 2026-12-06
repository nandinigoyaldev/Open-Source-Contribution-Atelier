"""
Retention for the notification delivery ledger.

Without a limit the attempt log and the delivery table grow with every notification ever sent.
``purge_notification_ledger`` removes old rows in bounded batches. It never touches a delivery
that is still ``pending`` (still waiting to be delivered or retried), and a window of 0 keeps
that kind of row forever.

Settings (days):

* ``NOTIFICATION_ATTEMPT_RETENTION_DAYS`` (default 30): attempt rows, the detailed log.
* ``NOTIFICATION_DELIVERY_RETENTION_DAYS`` (default 90): delivered rows (sent, opened, clicked, bounced).
* ``NOTIFICATION_FAILED_RETENTION_DAYS`` (default 180): failed deliveries and dead letters, kept
  longer because they are what someone investigates.
"""

import logging
from datetime import timedelta
from typing import Any, ContextManager, cast

from django.conf import settings
from django.db import connections, router, transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone

from .models import (
    NotificationAttempt,
    NotificationDeadLetter,
    NotificationDelivery,
    NotificationOutbox,
)

logger = logging.getLogger(__name__)

DEFAULT_ATTEMPT_DAYS = 30
DEFAULT_DELIVERY_DAYS = 90
DEFAULT_FAILED_DAYS = 180

DELIVERED_STATUSES = ("sent", "opened", "clicked", "bounced", "batched", "cancelled")


def retention_windows() -> dict:
    """The configured windows in days; ``0`` means keep forever."""

    def days(name, default):
        try:
            return max(0, int(getattr(settings, name, default)))
        except (TypeError, ValueError):
            return default

    return {
        "attempts": days("NOTIFICATION_ATTEMPT_RETENTION_DAYS", DEFAULT_ATTEMPT_DAYS),
        "deliveries": days(
            "NOTIFICATION_DELIVERY_RETENTION_DAYS", DEFAULT_DELIVERY_DAYS
        ),
        "failed": days("NOTIFICATION_FAILED_RETENTION_DAYS", DEFAULT_FAILED_DAYS),
    }


def _delete_in_batches(
    queryset, batch_size: int, max_rows: int = 10000, details=None
) -> int:
    """Lock and re-evaluate the original eligibility predicate before each delete.

    The scan budget counts selected rows, including rows changed by another worker,
    so a live table cannot make one cleanup invocation run forever.
    """
    queryset = queryset.using(router.db_for_write(queryset.model))
    alias = queryset.db
    deleted = examined = 0
    while examined < max_rows:
        with cast(ContextManager[None], transaction.atomic(using=alias)):
            locks = (
                {"skip_locked": True}
                if connections[alias].features.has_select_for_update_skip_locked
                else {}
            )
            ids = list(
                queryset.order_by("pk")
                .select_for_update(**locks)
                .values_list("pk", flat=True)[: min(batch_size, max_rows - examined)]
            )
            if not ids:
                break
            examined += len(ids)
            # Retain status/time/child predicates: deleting by pk alone loses them.
            _, per_model = queryset.filter(pk__in=ids).delete()
            deleted += per_model.get(cast(Any, queryset.model)._meta.label, 0)
            if details is not None:
                details["examined"] += len(ids)
                details["cascaded_attempts"] += (
                    per_model.get(cast(Any, NotificationAttempt)._meta.label, 0)
                    if queryset.model is not NotificationAttempt
                    else 0
                )
        if len(ids) < batch_size:
            break
    return deleted


def _safe_deliveries(queryset):
    """A retained outbox key is still a dedupe receipt, even after dispatch."""
    active = NotificationAttempt.objects.filter(
        delivery_id=OuterRef("pk"), outcome="started"
    )
    receipts = NotificationOutbox.objects.filter(
        recipient_id=OuterRef("recipient_id"), idempotency_key=OuterRef("dedupe_key")
    )
    return queryset.alias(_active=Exists(active), _receipt=Exists(receipts)).filter(
        _active=False, _receipt=False, claimed_at__isnull=True
    )


def purge_notification_ledger(
    now=None,
    dry_run: bool = False,
    batch_size: int = 1000,
    max_rows: int = 10000,
    include_details: bool = False,
) -> dict:
    """
    Remove ledger rows older than the retention windows.

    Returns how many rows were (or, with ``dry_run``, would be) removed per table. Attempts go
    first by their own, shorter window; removing a delivery also removes its remaining attempts.
    """
    if (
        isinstance(batch_size, bool)
        or not isinstance(batch_size, int)
        or batch_size < 1
        or isinstance(max_rows, bool)
        or not isinstance(max_rows, int)
        or max_rows < 1
    ):
        raise ValueError("batch_size and max_rows must be positive integers")
    now = now or timezone.now()
    windows = retention_windows()
    plan = []

    if windows["attempts"]:
        plan.append(
            (
                "attempts",
                NotificationAttempt.objects.filter(
                    created_at__lt=now - timedelta(days=windows["attempts"])
                ).exclude(outcome="started"),
            )
        )
    if windows["deliveries"]:
        plan.append(
            (
                "deliveries",
                NotificationDelivery.objects.filter(
                    status__in=DELIVERED_STATUSES,
                    created_at__lt=now - timedelta(days=windows["deliveries"]),
                ),
            )
        )
    if windows["failed"]:
        cutoff = now - timedelta(days=windows["failed"])
        plan.append(
            (
                "failed_deliveries",
                NotificationDelivery.objects.filter(
                    status="failed", updated_at__lt=cutoff
                ),
            )
        )
        plan.append(
            (
                "dead_letters",
                NotificationDeadLetter.objects.filter(failed_at__lt=cutoff),
            )
        )

    # Use the same eligibility definitions for preview and apply.
    plan = [
        (
            name,
            (_safe_deliveries(qs) if qs.model is NotificationDelivery else qs).using(
                router.db_for_write(qs.model)
            ),
        )
        for name, qs in plan
    ]
    counts: dict[str, Any] = {
        "attempts": 0,
        "deliveries": 0,
        "failed_deliveries": 0,
        "dead_letters": 0,
    }
    details = {"examined": 0, "cascaded_attempts": 0, "has_more": False}
    remaining = max_rows
    # Snapshot counts for dry run: exclude attempt rows directly purged earlier.
    direct_attempt_ids = None
    if dry_run and plan and plan[0][0] == "attempts":
        direct_attempt_ids = list(
            plan[0][1].order_by("pk").values_list("pk", flat=True)[:remaining]
        )
    for name, queryset in plan:
        if dry_run:
            ids = list(queryset.order_by("pk").values_list("pk", flat=True)[:remaining])
            counts[name] = len(ids)
            details["examined"] += len(ids)
            if queryset.model is NotificationDelivery:
                children = NotificationAttempt.objects.using(queryset.db).filter(
                    delivery_id__in=ids
                )
                if direct_attempt_ids is not None:
                    children = children.exclude(pk__in=direct_attempt_ids)
                details["cascaded_attempts"] += children.count()
        else:
            before = details["examined"]
            counts[name] = (
                _delete_in_batches(queryset, batch_size, remaining, details)
                if remaining
                else 0
            )
            ids = [None] * (details["examined"] - before)
        remaining -= len(ids)
        if dry_run and queryset.count() > len(ids):
            details["has_more"] = True
    if not dry_run:
        details["has_more"] = any(qs.exists() for _, qs in plan)
    if include_details:
        counts["details"] = details

    if not dry_run and any(counts.values()):
        logger.info("Purged notification ledger: %s", counts)
    return counts
