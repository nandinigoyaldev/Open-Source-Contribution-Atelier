"""Periodic maintenance tasks for personal notes."""

import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from .models import Note, get_note_retention_days

logger = logging.getLogger(__name__)


@shared_task(name="notes.purge_expired_notes")
def purge_expired_notes(retention_days: int | None = None) -> int:
    """
    Permanently delete soft-deleted notes whose retention window has expired.
    """
    days = retention_days if retention_days is not None else get_note_retention_days()
    cutoff = timezone.now() - timedelta(days=days)
    expired_qs = Note.deleted_objects.filter(deleted_at__lt=cutoff)
    deleted_count, _ = expired_qs.hard_delete()
    if deleted_count:
        logger.info(
            "Purged %d expired soft-deleted notes (retention=%d days)",
            deleted_count,
            days,
        )
    return deleted_count
