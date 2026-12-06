import pytest
from django.contrib.auth import get_user_model
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.notifications.models import Notification

User = get_user_model()


@pytest.mark.django_db
def test_unread_count_requires_authentication():
    response = APIClient().get(reverse("notification-unread-count"))

    assert response.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
def test_unread_count_is_scoped_to_requesting_user_and_unread_items():
    user = User.objects.create_user(username="unread-owner")
    other_user = User.objects.create_user(username="unread-other")
    Notification.objects.create(
        recipient=user,
        notif_type="badge",
        title="Unread",
        message="Unread notification",
    )
    Notification.objects.create(
        recipient=user,
        notif_type="badge",
        title="Read",
        message="Read notification",
        is_read=True,
    )
    Notification.objects.create(
        recipient=other_user,
        notif_type="badge",
        title="Other user's unread",
        message="Private notification",
    )

    client = APIClient()
    client.force_authenticate(user=user)
    response = client.get(reverse("notification-unread-count"))

    assert response.status_code == status.HTTP_200_OK
    assert response.data == {"unread_count": 1}


@pytest.mark.django_db
def test_unread_count_returns_zero_when_empty():
    user = User.objects.create_user(username="unread-empty")
    client = APIClient()
    client.force_authenticate(user=user)

    response = client.get(reverse("notification-unread-count"))

    assert response.status_code == status.HTTP_200_OK
    assert response.data == {"unread_count": 0}


@pytest.mark.django_db
def test_unread_count_updates_after_notification_is_marked_read():
    user = User.objects.create_user(username="unread-mark-read")
    notification = Notification.objects.create(
        recipient=user,
        notif_type="badge",
        title="Unread",
        message="Unread notification",
    )
    client = APIClient()
    client.force_authenticate(user=user)
    count_url = reverse("notification-unread-count")

    assert client.get(count_url).data == {"unread_count": 1}

    read_response = client.post(
        reverse("notification-mark-one", kwargs={"pk": notification.pk})
    )

    assert read_response.status_code == status.HTTP_200_OK
    assert client.get(count_url).data == {"unread_count": 0}


@pytest.mark.django_db
def test_unread_count_uses_one_query_regardless_of_notification_volume():
    user = User.objects.create_user(username="unread-query-count")
    client = APIClient()
    client.force_authenticate(user=user)
    count_url = reverse("notification-unread-count")
    Notification.objects.create(
        recipient=user,
        notif_type="badge",
        title="Notification 1",
        message="Notification message",
    )

    with CaptureQueriesContext(connection) as one_notification_queries:
        one_notification_response = client.get(count_url)

    Notification.objects.bulk_create(
        [
            Notification(
                recipient=user,
                notif_type="badge",
                title=f"Notification {index}",
                message="Notification message",
            )
            for index in range(2, 251)
        ]
    )

    with CaptureQueriesContext(connection) as many_notification_queries:
        many_notification_response = client.get(count_url)

    assert one_notification_response.data == {"unread_count": 1}
    assert many_notification_response.data == {"unread_count": 250}
    one_notification_count_queries = [
        query["sql"]
        for query in one_notification_queries
        if 'FROM "notifications_notification"' in query["sql"]
    ]
    many_notification_count_queries = [
        query["sql"]
        for query in many_notification_queries
        if 'FROM "notifications_notification"' in query["sql"]
    ]

    assert (
        len(one_notification_count_queries) == len(many_notification_count_queries) == 1
    )
