"""Retention must preserve live work and honor a bounded run budget."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from django.db.models.query import QuerySet
from django.utils import timezone

from apps.notifications.models import (
    NotificationAttempt,
    NotificationDelivery,
    NotificationOutbox,
)
from apps.notifications.retention import purge_notification_ledger

pytestmark = pytest.mark.django_db


def old_delivery(user, **kwargs):
    row = NotificationDelivery.objects.create(
        recipient=user, channel="email", status="sent", **kwargs
    )
    NotificationDelivery.objects.filter(pk=row.pk).update(
        created_at=timezone.now() - timedelta(days=500)
    )
    return row


def test_active_attempt_claim_and_retained_outbox_survive(user):
    active = old_delivery(user)
    NotificationAttempt.objects.create(
        delivery=active, attempt_number=1, outcome="started", started_at=timezone.now()
    )
    claimed = old_delivery(user, claimed_at=timezone.now())
    receipt = old_delivery(user, dedupe_key="retained-key")
    NotificationOutbox.objects.create(
        recipient=user, idempotency_key="retained-key", status="dispatched"
    )
    removable = old_delivery(user)
    assert purge_notification_ledger()["deliveries"] == 1
    assert set(NotificationDelivery.objects.values_list("pk", flat=True)) == {
        active.pk,
        claimed.pk,
        receipt.pk,
    }
    assert not NotificationDelivery.objects.filter(pk=removable.pk).exists()


def test_budget_and_preview_include_cascaded_attempts(user):
    rows = [old_delivery(user) for _ in range(3)]
    for row in rows:
        NotificationAttempt.objects.create(
            delivery=row, attempt_number=1, outcome="sent", started_at=timezone.now()
        )
    preview = purge_notification_ledger(
        max_rows=2, batch_size=1, dry_run=True, include_details=True
    )
    applied = purge_notification_ledger(max_rows=2, batch_size=1, include_details=True)
    assert preview == applied
    assert applied["deliveries"] == 2
    assert applied["details"] == {
        "examined": 2,
        "cascaded_attempts": 2,
        "has_more": True,
    }
    assert NotificationDelivery.objects.count() == 1
    assert (
        purge_notification_ledger(include_details=True)["details"]["has_more"] is False
    )


def test_delete_rechecks_status_after_selection(user):
    row = old_delivery(user)
    original = QuerySet.delete
    changed = False

    def change_before_delete(queryset):
        nonlocal changed
        if queryset.model is NotificationDelivery and not changed:
            changed = True
            NotificationDelivery.objects.filter(pk=row.pk).update(status="pending")
        return original(queryset)

    with patch.object(QuerySet, "delete", change_before_delete):
        result = purge_notification_ledger(max_rows=1, include_details=True)
    assert result["deliveries"] == 0
    assert NotificationDelivery.objects.get(pk=row.pk).status == "pending"
    assert result["details"]["examined"] == 1


@pytest.mark.parametrize(
    "option", [{"batch_size": 0}, {"max_rows": 0}, {"max_rows": True}]
)
def test_invalid_budget_rejected(option):
    with pytest.raises(ValueError):
        purge_notification_ledger(**option)


def test_cleanup_does_not_read_continuation_from_a_replica(user):
    from django.db import router

    old_delivery(user)
    with patch.object(
        router, "db_for_read", side_effect=AssertionError("Replica read")
    ):
        result = purge_notification_ledger(include_details=True)
    assert result["deliveries"] == 1
    assert result["details"]["has_more"] is False
