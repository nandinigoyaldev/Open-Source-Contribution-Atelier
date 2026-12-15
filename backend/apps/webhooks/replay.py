"""
Replaying webhook deliveries by hand.

A replay sends a delivery that already exists again, for example after a
consumer fixed its handler. Every replay path goes through this module: the
owner's retry button (``POST /api/webhooks/deliveries/<id>/replay/``), the admin
replay endpoint (``POST /api/webhooks/admin/replay/``), the
``replay_dead_webhooks`` command and the dead letter admin action. So they all
follow the same rules:

* Only a ``failed`` or ``dead`` delivery is sent again. One that already
  succeeded is never sent again, and neither is one that is still ``pending`` or
  ``retrying`` (its task is still queued), so replaying a range of events cannot
  make a consumer process an event twice.
* The claim is one conditional UPDATE, so two replays of the same delivery
  cannot both pass it.
* A replay is marked: ``replay_count`` goes up, ``last_replayed_at`` and
  ``last_replayed_by`` are set, and the request goes out with
  ``X-Webhook-Replay: true`` and the same ``X-Webhook-Delivery-Id`` as before,
  so a consumer can tell it from a first send and drop it if it already has it.
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Optional, cast

from django.db.models import F
from django.utils import timezone

from .models import DeadLetterWebhook, WebhookDelivery, WebhookEndpoint

logger = logging.getLogger(__name__)

# A delivery can be replayed only from one of these states.
REPLAYABLE_STATUSES = ("failed", "dead")

# Most deliveries one batch request may replay, and how many it takes by default.
MAX_BATCH = 100
DEFAULT_BATCH = 50

# Why a delivery was not replayed. These strings are part of the API response.
SKIP_ALREADY_SUCCEEDED = "already_succeeded"
SKIP_IN_FLIGHT = "in_flight"
SKIP_ENDPOINT_INACTIVE = "endpoint_inactive"
SKIP_CIRCUIT_OPEN = "circuit_open"
SKIP_ENQUEUE_FAILED = "enqueue_failed"

# Audit operation written for each delivery the admin endpoint replays.
WEBHOOK_DELIVERY_REPLAYED = "webhook_delivery.replayed"


def claim_for_replay(delivery_id: int, actor: Any = None) -> bool:
    """
    Move a failed or dead delivery back to ``pending`` and mark it as replayed.

    Returns True if this call claimed it. Two callers racing for the same
    delivery cannot both get True, because the status check and the change are
    one UPDATE.
    """
    now = timezone.now()
    claimed = WebhookDelivery.objects.filter(
        pk=delivery_id, status__in=REPLAYABLE_STATUSES
    ).update(
        status="pending",
        attempt_count=0,
        next_retry_at=None,
        replay_count=F("replay_count") + 1,
        last_replayed_at=now,
        last_replayed_by=actor if getattr(actor, "is_authenticated", False) else None,
        # update() does not touch auto_now fields by itself.
        updated_at=now,
    )
    return bool(claimed)


def mark_dead_letter_replayed(delivery_id: int) -> None:
    """Flag the delivery's dead letter entry, if it has one, as replayed."""
    DeadLetterWebhook.objects.filter(delivery_id=delivery_id).update(
        replayed=True, replayed_at=timezone.now()
    )


def replay_skip_reason(delivery: WebhookDelivery) -> Optional[str]:
    """Why ``delivery`` must not be replayed now, or ``None`` if it can be."""
    endpoint = cast(WebhookEndpoint, delivery.endpoint)
    if delivery.status == "success":
        return SKIP_ALREADY_SUCCEEDED
    if delivery.status not in REPLAYABLE_STATUSES:
        return SKIP_IN_FLIGHT
    if not endpoint.is_active:
        return SKIP_ENDPOINT_INACTIVE
    # Same test deliver_webhook uses: it would fail the replay straight away.
    if endpoint.is_circuit_open() and not endpoint.is_half_open():
        return SKIP_CIRCUIT_OPEN
    return None


def _reason_after_lost_claim(delivery_id: int) -> str:
    """The delivery changed between reading it and claiming it: say what it is now."""
    current = (
        WebhookDelivery.objects.filter(pk=delivery_id)
        .values_list("status", flat=True)
        .first()
    )
    return SKIP_ALREADY_SUCCEEDED if current == "success" else SKIP_IN_FLIGHT


def _undo_claim(delivery: WebhookDelivery) -> None:
    """
    Put a claimed delivery back the way it was read, so that it is not left
    ``pending`` with nothing queued (which would block every later replay).
    """
    claimed_count = cast(int, delivery.replay_count) + 1
    WebhookDelivery.objects.filter(
        pk=delivery.pk, status="pending", replay_count=claimed_count
    ).update(
        status=delivery.status,
        attempt_count=delivery.attempt_count,
        next_retry_at=delivery.next_retry_at,
        replay_count=delivery.replay_count,
        last_replayed_at=delivery.last_replayed_at,
        last_replayed_by_id=getattr(delivery, "last_replayed_by_id", None),
        updated_at=timezone.now(),
    )


def replay_delivery_later(
    delivery: WebhookDelivery,
    actor: Any = None,
    enqueue: Optional[Callable[[int], Any]] = None,
) -> Optional[str]:
    """
    Claim ``delivery`` for a replay and queue its first attempt.

    ``delivery`` is the row as read before the call. Returns ``None`` when the
    replay was queued, otherwise the reason it was skipped (one of the
    ``SKIP_*`` values). A skipped delivery is not sent and keeps its state; if
    the queue refuses the job, the claim is undone. ``enqueue`` defaults to
    ``apps.webhooks.tasks.enqueue_delivery``.
    """
    if enqueue is None:
        from .tasks import enqueue_delivery

        enqueue = enqueue_delivery

    reason = replay_skip_reason(delivery)
    if reason:
        return reason
    if not claim_for_replay(delivery.pk, actor):
        return _reason_after_lost_claim(delivery.pk)
    try:
        enqueue(delivery.pk)
    except Exception:
        logger.exception("Could not queue replay of webhook delivery %s", delivery.pk)
        _undo_claim(delivery)
        return SKIP_ENQUEUE_FAILED
    mark_dead_letter_replayed(delivery.pk)
    return None


def build_batch_queryset(criteria: dict) -> Any:
    """Deliveries matching the validated ``filter`` of a batch replay, oldest first."""
    queryset = WebhookDelivery.objects.select_related("endpoint").filter(
        status__in=criteria["status"]
    )
    if criteria.get("endpoint_id"):
        queryset = queryset.filter(endpoint_id=criteria["endpoint_id"])
    if criteria.get("event_type"):
        queryset = queryset.filter(event_type=criteria["event_type"])
    if criteria.get("dedupe_key"):
        queryset = queryset.filter(dedupe_key=criteria["dedupe_key"])
    if criteria.get("created_after"):
        queryset = queryset.filter(created_at__gte=criteria["created_after"])
    if criteria.get("created_before"):
        queryset = queryset.filter(created_at__lt=criteria["created_before"])
    return queryset.order_by("created_at", "id")
