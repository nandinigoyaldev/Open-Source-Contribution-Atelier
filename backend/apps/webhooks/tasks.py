import hashlib
import logging

import requests
from django.utils import timezone
from django_q.tasks import async_task

from .models import (
    DeadLetterWebhook,
    WebhookDelivery,
    WebhookDeliveryLog,
    WebhookEndpoint,
)
from .replay import replay_delivery_later
from .security import build_signature_headers, compute_signature, serialize_payload
from .services.safe_client import SafeHTTPClient, SSRFProtectionError

logger = logging.getLogger(__name__)

# Maximum number of delivery attempts before moving to the Dead Letter Queue.
MAX_RETRIES = 5

# Base delay in seconds. Actual delay = BASE_DELAY_SECONDS * 2^(attempt-1)
# Attempt 1 → 60s, 2 → 120s, 3 → 240s, 4 → 480s, 5 → 960s (~16 min)
BASE_DELAY_SECONDS = 60


def _exponential_backoff(attempt: int) -> int:
    """Return the countdown in seconds for the given attempt number (1-indexed)."""
    return BASE_DELAY_SECONDS * (2 ** (attempt - 1))


def generate_signature(payload, secret):
    """Legacy payload-only signature (hex) of the serialized payload."""
    return compute_signature(secret, serialize_payload(payload))


def dispatch_event(event_type, payload, dedupe_key=None):
    """
    Finds all active webhooks subscribed to the given event_type
    and queues delivery tasks.

    If ``dedupe_key`` is given, dispatching the same key to the same endpoint
    again is a no-op, so a signal that fires twice for one event does not
    send it twice.
    """
    endpoints = WebhookEndpoint.objects.filter(is_active=True)
    for endpoint in endpoints:
        if event_type in endpoint.events or "*" in endpoint.events:
            if endpoint.is_circuit_open() and not endpoint.is_half_open():
                logger.warning(
                    "dispatch_event: circuit open for endpoint %s (%s), fast-failing delivery.",
                    endpoint.id,
                    endpoint.health_status,
                )
                WebhookDelivery.objects.create(
                    endpoint=endpoint,
                    event_type=event_type,
                    payload=payload,
                    status="failed",
                    response_body=f"Circuit open ({endpoint.health_status}) until {endpoint.circuit_broken_until}",
                    attempt_count=0,
                )
                continue

            if dedupe_key:
                delivery, created = WebhookDelivery.objects.get_or_create(
                    endpoint=endpoint,
                    dedupe_key=dedupe_key,
                    defaults={
                        "event_type": event_type,
                        "payload": payload,
                        "status": "pending",
                        "attempt_count": 0,
                    },
                )
            else:
                delivery = WebhookDelivery.objects.create(
                    endpoint=endpoint,
                    event_type=event_type,
                    payload=payload,
                    status="pending",
                    attempt_count=0,
                )
                created = True
            if not created:
                logger.info(
                    "dispatch_event: %s with key %s already queued for endpoint %s, skipping.",
                    event_type,
                    dedupe_key,
                    endpoint.id,
                )
                continue
            async_task(
                "apps.webhooks.tasks.deliver_webhook",
                delivery.id,
                attempt=1,
            )


def _move_to_dlq(delivery: WebhookDelivery, reason: str) -> None:
    """Move a permanently failed delivery to the Dead Letter Queue."""
    delivery.status = "dead"
    delivery.save(update_fields=["status", "updated_at"])
    DeadLetterWebhook.objects.get_or_create(
        delivery=delivery,
        defaults={"reason": reason},
    )
    logger.error(
        "Webhook delivery %s moved to DLQ after %d attempts. Reason: %s",
        delivery.id,
        delivery.attempt_count,
        reason,
    )


def deliver_webhook(delivery_id, attempt=1):
    """
    Attempt to deliver a webhook payload. On failure, schedules a retry with
    exponential backoff. After MAX_RETRIES exhausted, moves the delivery to
    the Dead Letter Queue (DeadLetterWebhook).
    """
    try:
        delivery = WebhookDelivery.objects.get(id=delivery_id)
    except WebhookDelivery.DoesNotExist:
        logger.warning("deliver_webhook: delivery %s not found, skipping.", delivery_id)
        return

    # Claim this attempt before sending. The queue is at-least-once, so the
    # same task can run twice; only the run that moves attempt_count forward
    # on a delivery that is still open gets to POST.
    claimed = (
        WebhookDelivery.objects.filter(id=delivery_id, attempt_count__lt=attempt)
        .exclude(status__in=["success", "dead"])
        .update(attempt_count=attempt)
    )
    if not claimed:
        logger.info(
            "deliver_webhook: delivery %s attempt %d already handled or finished, skipping.",
            delivery_id,
            attempt,
        )
        return

    endpoint = delivery.endpoint
    if endpoint.is_circuit_open() and not endpoint.is_half_open():
        logger.warning(
            "deliver_webhook: circuit open for endpoint %s (%s), fast-failing delivery %s.",
            endpoint.id,
            endpoint.health_status,
            delivery.id,
        )
        delivery.status = "failed"
        delivery.response_body = f"Circuit open ({endpoint.health_status}) until {endpoint.circuit_broken_until}"
        delivery.save(update_fields=["status", "response_body", "updated_at"])
        return

    is_half_open_probe = endpoint.is_half_open()

    # Sign the exact bytes that go on the wire. The timestamp is taken now, so
    # every retry carries a fresh one and stays inside the receiver's window.
    body = serialize_payload(delivery.payload)

    headers = {
        "Content-Type": "application/json",
        "X-Webhook-Event": delivery.event_type,
        "X-Webhook-Attempt": str(attempt),
        # Same value on every retry and replay of this delivery, so receivers
        # can use it to drop duplicates.
        "X-Webhook-Delivery-Id": str(delivery.id),
    }
    if delivery.replay_count:
        # A replay is the same event again. Say so, so a consumer that already
        # handled this delivery id can tell it from a first send and drop it.
        headers["X-Webhook-Replay"] = "true"
        headers["X-Webhook-Replay-Count"] = str(delivery.replay_count)
    headers.update(build_signature_headers(endpoint.secret, body))

    delivery.attempt_count = attempt
    delivery.status = "retrying" if attempt > 1 else "pending"

    from apps.core.resilience import CircuitBreaker, CircuitOpenError

    cb = CircuitBreaker(
        f"webhook:{hashlib.md5(endpoint.target_url.encode('utf-8')).hexdigest()}",
        failure_threshold=5,
        recovery_timeout=30,
    )

    from django.conf import settings

    active_key_id = None
    signing_keys = getattr(settings, "WEBHOOK_SIGNING_KEYS", None)
    if (
        signing_keys
        and isinstance(signing_keys, (list, tuple))
        and len(signing_keys) > 0
    ):
        active_key_id = signing_keys[0][0]

    try:
        with cb:
            response = SafeHTTPClient.post(
                endpoint.target_url, data=body, headers=headers, timeout=5
            )
            delivery.status_code = response.status_code
            delivery.response_body = response.text[:2000]

            WebhookDeliveryLog.objects.create(
                delivery=delivery,
                status_code=delivery.status_code,
                response_body=delivery.response_body,
                key_id=active_key_id,
            )

            if 200 <= response.status_code < 300:
                delivery.status = "success"
                delivery.next_retry_at = None
                delivery.save()
                endpoint.refresh_from_db()
                endpoint.record_success()
                return

            # Retryable: rate-limited or server-side errors
            is_retryable = (
                response.status_code == 429 or response.status_code >= 500
            ) and not is_half_open_probe
            failure_reason = f"HTTP {response.status_code}: {response.text[:500]}"

    except SSRFProtectionError as exc:
        logger.warning(
            "deliver_webhook: SSRF protection blocked delivery %s to %s: %s",
            delivery.id,
            endpoint.target_url,
            exc,
        )
        failure_reason = f"SSRF Blocked: {exc!s}"
        delivery.status = "dead"
        delivery.response_body = failure_reason
        delivery.status_code = None
        delivery.save(update_fields=["status", "response_body", "updated_at"])
        WebhookDeliveryLog.objects.create(
            delivery=delivery,
            status_code=None,
            response_body=failure_reason,
            key_id=active_key_id,
        )
        _move_to_dlq(delivery, reason=failure_reason)
        return

    except CircuitOpenError as exc:
        is_retryable = True
        failure_reason = f"Circuit open: {exc!s}"
        delivery.response_body = failure_reason
        delivery.status_code = None
        WebhookDeliveryLog.objects.create(
            delivery=delivery,
            status_code=None,
            response_body=failure_reason,
            key_id=active_key_id,
        )

    except requests.exceptions.RequestException as exc:
        is_retryable = True
        failure_reason = str(exc)[:1000]
        delivery.response_body = failure_reason
        delivery.status_code = None
        WebhookDeliveryLog.objects.create(
            delivery=delivery,
            status_code=None,
            response_body=failure_reason,
            key_id=active_key_id,
        )

    # --- Schedule retry or move to DLQ ---
    if is_retryable and attempt < MAX_RETRIES:
        countdown = _exponential_backoff(attempt)
        delivery.status = "retrying"
        delivery.next_retry_at = timezone.now() + timezone.timedelta(seconds=countdown)
        delivery.save()

        async_task(
            "apps.webhooks.tasks.deliver_webhook",
            delivery_id,
            attempt=attempt + 1,
            q_options={"timeout": countdown + 30},
        )
        logger.warning(
            "Webhook delivery %s attempt %d failed (%s). Retrying in %ds.",
            delivery_id,
            attempt,
            failure_reason[:100],
            countdown,
        )
    else:
        delivery.save()
        _move_to_dlq(delivery, failure_reason)
        try:
            endpoint.refresh_from_db()
            endpoint.record_failure(failure_reason)
        except Exception as exc:
            logger.warning(
                "deliver_webhook: failed to record failure on endpoint %s: %s",
                endpoint.id,
                exc,
            )


def enqueue_delivery(delivery_id: int) -> None:
    """Queue the first attempt of a delivery on the task queue."""
    async_task("apps.webhooks.tasks.deliver_webhook", delivery_id, attempt=1)


def replay_delivery(dlq_entry_id: int, actor=None) -> bool:
    """
    Requeue a dead-lettered webhook delivery for a fresh attempt.
    Called by the replay_dead_webhooks management command or admin action.

    Follows the same rules as every other replay (see ``apps.webhooks.replay``):
    only a failed or dead delivery is sent again, so an entry whose delivery
    has succeeded since is skipped, and the replay is marked for the consumer.
    Returns True if the delivery was queued.
    """
    try:
        dlq = DeadLetterWebhook.objects.select_related("delivery__endpoint").get(
            id=dlq_entry_id
        )
    except DeadLetterWebhook.DoesNotExist:
        logger.error("replay_delivery: DLQ entry %s not found.", dlq_entry_id)
        return False

    delivery = dlq.delivery
    skipped = replay_delivery_later(delivery, actor=actor, enqueue=enqueue_delivery)
    if skipped:
        logger.info(
            "replay_delivery: DLQ entry %s (delivery %s) not replayed: %s.",
            dlq_entry_id,
            delivery.id,
            skipped,
        )
        return False
    logger.info(
        "Queued replay for DLQ entry %s (delivery %s).", dlq_entry_id, delivery.id
    )
    return True
