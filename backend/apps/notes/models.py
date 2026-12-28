from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.core.models import SoftDeleteModel

DEFAULT_NOTE_RETENTION_DAYS = 30


def get_note_retention_days() -> int:
    return max(
        1,
        int(
            getattr(
                settings,
                "NOTE_SOFT_DELETE_RETENTION_DAYS",
                DEFAULT_NOTE_RETENTION_DAYS,
            )
        ),
    )


class Note(SoftDeleteModel):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notes"
    )
    title = models.CharField(max_length=255, blank=True)
    encrypted_content = models.TextField()
    iv = models.CharField(max_length=255)
    version = models.PositiveIntegerField(default=1)
    client_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def is_within_retention_window(
        self, retention_days: int | None = None, now=None
    ) -> bool:
        """Return True if this soft-deleted note is still within the restore window."""
        if not self.is_deleted or self.deleted_at is None:
            return False
        days = (
            retention_days if retention_days is not None else get_note_retention_days()
        )
        ref = now or timezone.now()
        return (ref - self.deleted_at) <= timedelta(days=days)

    def __str__(self):
        return f"Note by {self.user.username} at {self.created_at}"
