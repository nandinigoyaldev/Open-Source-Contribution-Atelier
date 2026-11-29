import json
import logging
import uuid
from datetime import datetime, timedelta
from typing import Any, Tuple

import requests
from celery import shared_task
from django.conf import settings
from django.core.files.storage import Storage
from django.db import router, transaction
from django.utils import timezone

from apps.audit.archive_storage import (
    get_archive_storage,
    location_of,
    write_archive,
)
from apps.audit.chain import anchor_pruned_rows, row_problems, verify_chain
from apps.audit.models import AuditEvent

logger = logging.getLogger(__name__)

_CHECKPOINT_TIMEOUT_SECONDS = 10

# SQLite limits how many parameters one query may carry.
_DELETE_BATCH_SIZE = 500


@shared_task
def archive_audit_events(dry_run: bool = False):
    """
    Archive audit events older than the configured TTL (default 90 days) to the
    archive storage, then delete them from the database.

    Events are handled in batches of AUDIT_ARCHIVE_BATCH_SIZE, oldest first. A
    batch is deleted only after its archive and manifest have been read back and
    verified, so a failed run keeps every unverified row and the next run picks
    up where it stopped. With ``dry_run`` nothing is written or deleted and the
    number of events that are old enough is returned.
    """
    retention_days = getattr(settings, "AUDIT_RETENTION_DAYS", 90)
    now = timezone.now()
    # A cutoff before year 1 cannot match any stored timestamp.
    if retention_days >= now.toordinal():
        return 0
    cutoff = now - timedelta(days=retention_days)

    using = router.db_for_write(AuditEvent)
    old_events = AuditEvent.objects.using(using).filter(created_at__lt=cutoff)
    old_ids = list(old_events.order_by("created_at", "pk").values_list("pk", flat=True))

    if not old_ids:
        logger.info("No audit events to archive.")
        return 0
    if dry_run:
        logger.info("Dry run: %d audit events are old enough to archive.", len(old_ids))
        return len(old_ids)

    storage = get_archive_storage()
    batch_size = max(1, getattr(settings, "AUDIT_ARCHIVE_BATCH_SIZE", 5000))
    deleted_count = 0
    held_back = 0
    for start in range(0, len(old_ids), batch_size):
        batch_ids = old_ids[start : start + batch_size]
        deleted, held = _archive_batch(batch_ids, storage, now, using)
        deleted_count += deleted
        held_back += held

    if held_back:
        logger.error(
            "Kept %d old audit events that fail the hash chain check. "
            "Run verify_audit_chain.",
            held_back,
        )

    logger.info("Deleted %d archived audit events from database.", deleted_count)
    return deleted_count


def _archive_batch(
    batch_ids: list, storage: Storage, now: datetime, using: str
) -> Tuple[int, int]:
    """Archive and delete one batch. Returns (deleted, held back)."""
    serialized_events = []
    links = []
    ids = []
    held_back = 0
    for start in range(0, len(batch_ids), _DELETE_BATCH_SIZE):
        chunk = batch_ids[start : start + _DELETE_BATCH_SIZE]
        for event in AuditEvent.objects.using(using).filter(pk__in=chunk):
            # A row that fails its own check is evidence. Pruning it would hide
            # it behind an anchor, so it stays for verify_audit_chain to report.
            if event.sequence is None or row_problems(AuditEvent.chain, event):
                held_back += 1
                continue
            ids.append(event.id)
            links.append((event.sequence, event.previous_hash, event.hash))
            serialized_events.append(
                {
                    "id": event.id,
                    "actor_id": event.actor_id,
                    "action": event.action,
                    "resource_type": event.resource_type,
                    "resource_id": event.resource_id,
                    "before": event.before,
                    "after": event.after,
                    "correlation_id": event.correlation_id,
                    "ip_address": event.ip_address,
                    "user_agent": event.user_agent,
                    "created_at": event.created_at.isoformat(),
                    "extra": event.extra,
                    "actor_ref": event.actor_ref,
                    "sequence": event.sequence,
                    "previous_hash": event.previous_hash,
                    "hash": event.hash,
                }
            )

    if not ids:
        return 0, held_back

    # Newest first, as in earlier archives.
    serialized_events.sort(key=lambda row: (row["created_at"], row["id"]), reverse=True)

    timestamp = now.strftime("%Y%m%d_%H%M%S")
    # Anchors point at this file, so two batches must never share a name.
    name = f"audit_archive_{timestamp}_{uuid.uuid4().hex}.json"
    sequences = [link[0] for link in links]
    write_archive(
        storage,
        name,
        json.dumps(serialized_events, indent=2).encode("utf-8"),
        {
            "events": len(ids),
            "first_sequence": min(sequences),
            "last_sequence": max(sequences),
            "created_at": now.isoformat(),
        },
    )
    archive_location = location_of(storage, name)

    logger.info("Archived %d audit events to %s", len(ids), archive_location)

    # Anchors and delete commit together, so the chain never has an unexplained
    # hole. QuerySet.delete() does not go through AuditEvent.delete(), which
    # always raises.
    deleted_count = 0
    # Typed as Any: without Django stubs, atomic(using=...) reads as a decorator.
    atomic: Any = transaction.atomic
    with atomic(using=using):
        anchor_pruned_rows(AuditEvent.chain, links, using, archive_location)
        for start in range(0, len(ids), _DELETE_BATCH_SIZE):
            batch = ids[start : start + _DELETE_BATCH_SIZE]
            deleted_count += (
                AuditEvent.objects.using(using).filter(pk__in=batch).delete()[0]
            )
        if deleted_count != len(ids):
            raise RuntimeError(
                "Audit events changed during archiving, nothing was deleted."
            )

    return deleted_count, held_back


@shared_task
def publish_audit_checkpoints():
    """
    Verify both hash chains and send their current heads outside the database:
    always to the log, and to AUDIT_CHECKPOINT_URL when it is set. Raises when
    a chain fails or the checkpoints cannot be delivered.
    """
    from apps.audit.management.commands.verify_audit_chain import CHAINED_MODELS

    checkpoints = []
    failed = []
    for name, model in sorted(CHAINED_MODELS.items()):
        report = verify_chain(model)
        if not report.ok:
            failed.append(name)
            logger.error(
                "Audit chain %s failed verification, no checkpoint published.", name
            )
        elif report.head_sequence:
            checkpoint = f"{name}:{report.head_sequence}:{report.head_hash}"
            checkpoints.append(checkpoint)
            logger.info("Audit chain checkpoint %s", checkpoint)

    url = getattr(settings, "AUDIT_CHECKPOINT_URL", "")
    if url and (checkpoints or failed):
        # The URL may carry a token, so it stays out of logs and tracebacks.
        try:
            response = requests.post(
                url,
                json={"checkpoints": checkpoints, "failed": failed},
                timeout=_CHECKPOINT_TIMEOUT_SECONDS,
                allow_redirects=False,
            )
            outcome = f"HTTP {response.status_code}"
            delivered = 200 <= response.status_code < 300
        except requests.RequestException as error:
            outcome = type(error).__name__
            delivered = False
        if not delivered:
            raise RuntimeError(f"Audit checkpoints were not delivered: {outcome}")

    if failed:
        raise RuntimeError(f"Audit chain verification failed: {', '.join(failed)}")
    return checkpoints
