import json

import pytest
from django.contrib.auth import get_user_model
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework.test import APIClient

from apps.notifications.models import Notification
from apps.notifications.serializers import MAX_BULK_NOTIFICATION_IDS
from apps.notifications.views import MAX_BULK_READ_BODY_BYTES

pytestmark = pytest.mark.django_db


@pytest.fixture
def setup_notifications():
    user = get_user_model().objects.create_user(username="bulk_owner")
    other = get_user_model().objects.create_user(username="bulk_other")
    own = [
        Notification.objects.create(recipient=user, title="Own", message="Test")
        for _ in range(3)
    ]
    foreign = Notification.objects.create(
        recipient=other, title="Other", message="Test"
    )
    client = APIClient()
    client.force_authenticate(user=user)
    return client, own, foreign


def test_selected_ids_are_scoped_idempotent_and_use_one_update(setup_notifications):
    from django.db import connection

    client, own, foreign = setup_notifications
    url = reverse("notification-bulk-read")
    payload = {"ids": [own[0].pk, own[1].pk, foreign.pk, 999999, own[0].pk]}
    with CaptureQueriesContext(connection) as queries:
        response = client.post(url, payload, format="json")
    assert response.status_code == 200
    assert response.json() == {"marked_read": 2}
    assert sum(q["sql"].lstrip().upper().startswith("UPDATE ") for q in queries) == 1
    assert client.post(url, payload, format="json").json() == {"marked_read": 0}
    own[0].refresh_from_db()
    own[1].refresh_from_db()
    own[2].refresh_from_db()
    foreign.refresh_from_db()
    assert own[0].is_read and own[1].is_read
    assert not own[2].is_read and not foreign.is_read
    digest = client.get(reverse("notification-digest"))
    assert digest.json()["unread_count"] == 1
    # Foreign and nonexistent IDs have indistinguishable results.
    assert (
        client.post(url, {"ids": [foreign.pk]}, format="json").json()
        == client.post(url, {"ids": [999999]}, format="json").json()
    )


def test_all_unread_is_scoped_and_idempotent(setup_notifications):
    client, own, foreign = setup_notifications
    own[0].is_read = True
    own[0].save(update_fields=["is_read"])
    url = reverse("notification-bulk-read")
    assert client.post(url, {"all_unread": True}, format="json").json() == {
        "marked_read": 2
    }
    assert client.post(url, {"all_unread": True}, format="json").json() == {
        "marked_read": 0
    }
    foreign.refresh_from_db()
    assert not foreign.is_read


def test_authentication_required(setup_notifications):
    _, own, _ = setup_notifications
    response = APIClient().post(
        reverse("notification-bulk-read"), {"ids": [own[0].pk]}, format="json"
    )
    assert response.status_code in (401, 403)
    own[0].refresh_from_db()
    assert not own[0].is_read


@pytest.mark.parametrize(
    "payload",
    [
        {},
        [],
        None,
        {"ids": []},
        {"ids": [0]},
        {"ids": [-1]},
        {"ids": [True]},
        {"ids": [1.0]},
        {"ids": ["1"]},
        {"ids": [2**63]},
        {"ids": "1"},
        {"all_unread": False},
        {"all_unread": 1},
        {"all_unread": "true"},
        {"ids": [1], "all_unread": True},
        {"ids": [1], "extra": 1},
        {"ids": list(range(1, MAX_BULK_NOTIFICATION_IDS + 2))},
    ],
)
def test_invalid_payloads_do_not_update(setup_notifications, payload):
    client, own, _ = setup_notifications
    response = client.post(
        reverse("notification-bulk-read"),
        json.dumps(payload),
        content_type="application/json",
    )
    assert response.status_code == 400
    assert (
        Notification.objects.filter(
            pk__in=[item.pk for item in own], is_read=False
        ).count()
        == 3
    )


def test_body_limit_and_malformed_json(setup_notifications):
    client, own, _ = setup_notifications
    url = reverse("notification-bulk-read")
    response = client.post(
        url, b" " * (MAX_BULK_READ_BODY_BYTES + 1), content_type="application/json"
    )
    assert response.status_code == 413
    assert (
        client.post(url, b'{"ids": [', content_type="application/json").status_code
        == 400
    )
    assert (
        Notification.objects.filter(
            pk__in=[item.pk for item in own], is_read=False
        ).count()
        == 3
    )


def test_limits_are_inclusive(setup_notifications):
    client, own, _ = setup_notifications
    url = reverse("notification-bulk-read")
    ids = [own[0].pk] * MAX_BULK_NOTIFICATION_IDS
    raw = json.dumps({"ids": ids}).encode()
    raw += b" " * (MAX_BULK_READ_BODY_BYTES - len(raw))
    response = client.post(url, raw, content_type="application/json")
    assert response.status_code == 200
    assert response.json() == {"marked_read": 1}
