"""
Admin replay of webhook deliveries (POST /api/webhooks/admin/replay/), issue #3754.

Nothing here touches the network: the task queue (``tasks.async_task``) and the
HTTP client (``tasks.SafeHTTPClient.post``) are mocked, and ``run_queued`` plays
the worker by calling ``deliver_webhook`` for every task that was queued.
"""

from datetime import timedelta
from io import StringIO
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditEvent
from apps.webhooks.models import (
    DeadLetterWebhook,
    WebhookDelivery,
    WebhookDeliveryLog,
    WebhookEndpoint,
)
from apps.webhooks.replay import (
    MAX_BATCH,
    SKIP_ALREADY_SUCCEEDED,
    SKIP_CIRCUIT_OPEN,
    SKIP_ENDPOINT_INACTIVE,
    SKIP_ENQUEUE_FAILED,
    SKIP_IN_FLIGHT,
    WEBHOOK_DELIVERY_REPLAYED,
    replay_delivery_later,
)
from apps.webhooks.tasks import deliver_webhook, replay_delivery
from apps.webhooks.throttles import WebhookReplayRateThrottle

User: Any = get_user_model()

URL = "/api/webhooks/admin/replay/"


def api_client(user=None) -> Any:
    """APIClient typed as Any: without django-stubs Pyright types its responses as WSGIRequest."""
    client = APIClient()
    if user is not None:
        client.force_authenticate(user=user)
    return client


@pytest.fixture
def staff():
    return User.objects.create_user(username="ops", password="pw12345!", is_staff=True)


@pytest.fixture
def owner():
    return User.objects.create_user(username="hook-owner", password="pw12345!")


@pytest.fixture
def staff_client(staff):
    return api_client(staff)


@pytest.fixture
def endpoint(owner):
    return WebhookEndpoint._default_manager.create(
        user=owner, target_url="https://example.com/hook", events=["test.event"]
    )


@pytest.fixture
def other_endpoint(owner):
    return WebhookEndpoint._default_manager.create(
        user=owner, target_url="https://example.org/hook", events=["test.event"]
    )


@pytest.fixture
def queue():
    """The task queue. Replays are queued through tasks.enqueue_delivery."""
    with patch("apps.webhooks.tasks.async_task") as mocked:
        yield mocked


@pytest.fixture
def http_post():
    """What deliver_webhook calls to send. Answers 200."""
    with patch("apps.webhooks.tasks.SafeHTTPClient.post") as mocked:
        mocked.return_value = MagicMock(status_code=200, text="OK")
        yield mocked


def make_delivery(endpoint, status="failed", **extra):
    return WebhookDelivery._default_manager.create(
        endpoint=endpoint,
        event_type=extra.pop("event_type", "test.event"),
        payload={"hello": "world"},
        status=status,
        status_code=500 if status != "success" else 200,
        response_body="boom" if status != "success" else "OK",
        attempt_count=extra.pop("attempt_count", 3),
        **extra,
    )


def reload(delivery):
    return WebhookDelivery._default_manager.get(pk=delivery.pk)


def queued_ids(queue):
    return [c.args[1] for c in queue.call_args_list]


def run_queued(queue):
    """Play the worker: run every deliver_webhook task queued so far, in order."""
    for c in queue.call_args_list:
        assert c.args[0] == "apps.webhooks.tasks.deliver_webhook"
        deliver_webhook(c.args[1], attempt=c.kwargs["attempt"])


def sent_delivery_ids(http_post):
    return [
        int(c.kwargs["headers"]["X-Webhook-Delivery-Id"])
        for c in http_post.call_args_list
    ]


def replay_events():
    return [
        event
        for event in AuditEvent._default_manager.filter(
            resource_type="webhooks.webhookdelivery"
        ).order_by("id")
        if (event.extra or {}).get("operation") == WEBHOOK_DELIVERY_REPLAYED
    ]


@pytest.mark.django_db
class TestAccess:
    def test_anonymous_caller_is_rejected(self, endpoint, queue):
        delivery = make_delivery(endpoint)

        res = api_client().post(URL, {"delivery_id": delivery.pk}, format="json")

        assert res.status_code == 401
        queue.assert_not_called()

    def test_signed_in_user_who_is_not_staff_is_forbidden(self, owner, endpoint, queue):
        # Not even the owner of the endpoint: owners have their own retry button.
        delivery = make_delivery(endpoint)

        res = api_client(owner).post(URL, {"delivery_id": delivery.pk}, format="json")

        assert res.status_code == 403
        queue.assert_not_called()
        assert reload(delivery).replay_count == 0

    def test_organization_admin_role_is_not_enough(self, endpoint, queue):
        # The RBAC "Admin" role can be scoped to one organization. Replays reach
        # every tenant's endpoints, so only platform staff may send them.
        from apps.organizations.models import Organization
        from apps.rbac.models import Role, UserRole

        org = Organization._default_manager.create(name="Org A")
        role, _ = Role.objects.get_or_create(name="Admin")
        org_admin = User.objects.create_user(username="org-admin", password="pw")
        UserRole.objects.create(user=org_admin, role=role, organization=org)
        delivery = make_delivery(endpoint)

        res = api_client(org_admin).post(
            URL, {"delivery_id": delivery.pk}, format="json"
        )

        assert res.status_code == 403
        queue.assert_not_called()

    def test_superuser_who_is_not_flagged_staff_is_allowed(self, endpoint, queue):
        root = User.objects.create_superuser(username="root", password="pw")
        root.is_staff = False
        root.save()
        delivery = make_delivery(endpoint)

        res = api_client(root).post(URL, {"delivery_id": delivery.pk}, format="json")

        assert res.status_code == 202

    def test_post_only(self, staff_client):
        assert staff_client.get(URL).status_code == 405


@pytest.mark.django_db
class TestSingleReplay:
    def test_failed_delivery_is_queued_and_marked(
        self, staff, staff_client, endpoint, queue
    ):
        delivery = make_delivery(endpoint, "failed")

        res = staff_client.post(URL, {"delivery_id": delivery.pk}, format="json")

        assert res.status_code == 202
        assert res.data["queued"] == [delivery.pk]
        assert res.data["skipped"] == []
        assert res.data["dry_run"] is False
        queue.assert_called_once_with(
            "apps.webhooks.tasks.deliver_webhook", delivery.pk, attempt=1
        )
        delivery = reload(delivery)
        assert delivery.status == "pending"
        assert delivery.attempt_count == 0
        assert delivery.replay_count == 1
        assert delivery.last_replayed_at is not None
        assert delivery.last_replayed_by == staff

    def test_replay_is_flagged_on_the_wire_with_the_same_delivery_id(
        self, staff_client, endpoint, queue, http_post
    ):
        delivery = make_delivery(endpoint, "dead", attempt_count=5)

        staff_client.post(URL, {"delivery_id": delivery.pk}, format="json")
        run_queued(queue)

        http_post.assert_called_once()
        headers = http_post.call_args.kwargs["headers"]
        assert headers["X-Webhook-Replay"] == "true"
        assert headers["X-Webhook-Replay-Count"] == "1"
        assert headers["X-Webhook-Delivery-Id"] == str(delivery.pk)
        assert reload(delivery).status == "success"

    def test_first_send_has_no_replay_header(self, endpoint, http_post):
        delivery = make_delivery(endpoint, "pending", attempt_count=0)

        deliver_webhook(delivery.pk, attempt=1)

        headers = http_post.call_args.kwargs["headers"]
        assert "X-Webhook-Replay" not in headers
        assert "X-Webhook-Replay-Count" not in headers

    def test_dead_letter_entry_is_marked_replayed(self, staff_client, endpoint, queue):
        delivery = make_delivery(endpoint, "dead", attempt_count=5)
        dlq = DeadLetterWebhook._default_manager.create(
            delivery=delivery, reason="HTTP 500"
        )

        res = staff_client.post(URL, {"delivery_id": delivery.pk}, format="json")

        assert res.status_code == 202
        dlq.refresh_from_db()
        assert dlq.replayed is True
        assert dlq.replayed_at is not None

    def test_already_successful_delivery_has_no_side_effects(
        self, staff_client, endpoint, queue, http_post
    ):
        delivery = make_delivery(endpoint, "success", attempt_count=1)
        before = reload(delivery)
        logs_before = WebhookDeliveryLog._default_manager.count()

        res = staff_client.post(URL, {"delivery_id": delivery.pk}, format="json")
        run_queued(queue)

        assert res.status_code == 409
        assert res.data["queued"] == []
        assert res.data["skipped"] == [
            {"id": delivery.pk, "reason": SKIP_ALREADY_SUCCEEDED}
        ]
        queue.assert_not_called()
        http_post.assert_not_called()
        after = reload(delivery)
        assert after.status == "success"
        assert after.attempt_count == before.attempt_count
        assert after.replay_count == 0
        assert after.last_replayed_at is None
        assert after.updated_at == before.updated_at
        assert WebhookDeliveryLog._default_manager.count() == logs_before
        assert replay_events() == []

    @pytest.mark.parametrize("state", ["pending", "retrying"])
    def test_delivery_with_a_send_still_queued_is_not_replayed(
        self, state, staff_client, endpoint, queue
    ):
        delivery = make_delivery(endpoint, state)

        res = staff_client.post(URL, {"delivery_id": delivery.pk}, format="json")

        assert res.status_code == 409
        assert res.data["skipped"] == [{"id": delivery.pk, "reason": SKIP_IN_FLIGHT}]
        queue.assert_not_called()
        assert reload(delivery).status == state

    def test_second_request_while_the_first_replay_is_queued_is_a_409(
        self, staff_client, endpoint, queue
    ):
        delivery = make_delivery(endpoint, "failed")

        first = staff_client.post(URL, {"delivery_id": delivery.pk}, format="json")
        second = staff_client.post(URL, {"delivery_id": delivery.pk}, format="json")

        assert first.status_code == 202
        assert second.status_code == 409
        assert second.data["skipped"][0]["reason"] == SKIP_IN_FLIGHT
        assert queue.call_count == 1
        assert reload(delivery).replay_count == 1

    def test_replay_task_that_runs_twice_sends_once(
        self, staff_client, endpoint, queue, http_post
    ):
        # The queue is at-least-once: the same task may be handed out twice.
        delivery = make_delivery(endpoint, "failed")
        staff_client.post(URL, {"delivery_id": delivery.pk}, format="json")

        run_queued(queue)
        run_queued(queue)

        assert http_post.call_count == 1

    def test_unknown_delivery_is_a_404(self, staff_client, queue):
        res = staff_client.post(URL, {"delivery_id": 999999}, format="json")

        assert res.status_code == 404
        queue.assert_not_called()

    def test_inactive_endpoint_is_skipped(self, staff_client, endpoint, queue):
        endpoint.is_active = False
        endpoint.save()
        delivery = make_delivery(endpoint, "failed")

        res = staff_client.post(URL, {"delivery_id": delivery.pk}, format="json")

        assert res.status_code == 409
        assert res.data["skipped"][0]["reason"] == SKIP_ENDPOINT_INACTIVE
        queue.assert_not_called()
        assert reload(delivery).replay_count == 0

    def test_endpoint_with_an_open_circuit_is_skipped(
        self, staff_client, endpoint, queue
    ):
        endpoint.health_status = WebhookEndpoint.HEALTH_STATUS_SUSPENDED
        endpoint.save()
        delivery = make_delivery(endpoint, "failed")

        res = staff_client.post(URL, {"delivery_id": delivery.pk}, format="json")

        assert res.status_code == 409
        assert res.data["skipped"][0]["reason"] == SKIP_CIRCUIT_OPEN
        queue.assert_not_called()

    def test_queue_outage_leaves_the_delivery_as_it_was(
        self, staff_client, endpoint, queue
    ):
        queue.side_effect = ConnectionError("broker down")
        delivery = make_delivery(endpoint, "dead", attempt_count=5)
        dlq = DeadLetterWebhook._default_manager.create(
            delivery=delivery, reason="HTTP 500"
        )

        res = staff_client.post(URL, {"delivery_id": delivery.pk}, format="json")

        assert res.status_code == 503
        assert res.data["skipped"][0]["reason"] == SKIP_ENQUEUE_FAILED
        delivery = reload(delivery)
        assert delivery.status == "dead"
        assert delivery.attempt_count == 5
        assert delivery.replay_count == 0
        assert delivery.last_replayed_at is None
        dlq.refresh_from_db()
        assert dlq.replayed is False
        assert replay_events() == []

        # Nothing is stuck: once the queue is back the replay goes through.
        queue.side_effect = None
        res = staff_client.post(URL, {"delivery_id": delivery.pk}, format="json")
        assert res.status_code == 202


@pytest.mark.django_db
class TestStaleRead:
    def test_delivery_that_succeeded_after_it_was_read_is_not_sent(self, endpoint):
        # Read while failed, then the original retry chain succeeded.
        stale = make_delivery(endpoint, "failed")
        WebhookDelivery._default_manager.filter(pk=stale.pk).update(status="success")
        enqueue = MagicMock()

        reason = replay_delivery_later(stale, enqueue=enqueue)

        assert reason == SKIP_ALREADY_SUCCEEDED
        enqueue.assert_not_called()
        assert reload(stale).replay_count == 0


@pytest.mark.django_db
class TestBatchReplay:
    def test_replays_failed_and_dead_deliveries_by_default(
        self, staff_client, endpoint, other_endpoint, queue
    ):
        failed = make_delivery(endpoint, "failed")
        dead = make_delivery(endpoint, "dead")
        for state in ("success", "pending", "retrying"):
            make_delivery(endpoint, state)
        elsewhere = make_delivery(other_endpoint, "failed")

        res = staff_client.post(
            URL, {"filter": {"endpoint_id": endpoint.pk}}, format="json"
        )

        assert res.status_code == 202
        assert res.data["matched"] == 2
        assert res.data["queued"] == [failed.pk, dead.pk]
        assert res.data["skipped"] == []
        assert res.data["truncated"] is False
        assert queued_ids(queue) == [failed.pk, dead.pk]
        assert reload(elsewhere).status == "failed"

    def test_successful_deliveries_in_a_batch_get_no_duplicate_send(
        self, staff_client, endpoint, queue, http_post
    ):
        failed = make_delivery(endpoint, "failed")
        done = make_delivery(endpoint, "success", attempt_count=1)
        done_before = reload(done)
        endpoint_before = WebhookEndpoint._default_manager.get(pk=endpoint.pk)

        res = staff_client.post(
            URL,
            {
                "filter": {
                    "endpoint_id": endpoint.pk,
                    "status": ["failed", "success"],
                }
            },
            format="json",
        )
        run_queued(queue)

        assert res.status_code == 202
        assert res.data["queued"] == [failed.pk]
        assert res.data["skipped"] == [
            {"id": done.pk, "reason": SKIP_ALREADY_SUCCEEDED}
        ]
        assert sent_delivery_ids(http_post) == [failed.pk]
        done_after = reload(done)
        assert done_after.status == "success"
        assert done_after.attempt_count == done_before.attempt_count
        assert done_after.replay_count == 0
        assert done_after.updated_at == done_before.updated_at
        assert not WebhookDeliveryLog._default_manager.filter(delivery=done).exists()
        endpoint_after = WebhookEndpoint._default_manager.get(pk=endpoint.pk)
        assert (
            endpoint_after.consecutive_failure_count
            == endpoint_before.consecutive_failure_count
        )

    def test_replaying_the_same_batch_again_sends_nothing_new(
        self, staff_client, endpoint, queue, http_post
    ):
        first = make_delivery(endpoint, "failed")
        second = make_delivery(endpoint, "dead")
        batch = {"filter": {"endpoint_id": endpoint.pk}}

        staff_client.post(URL, batch, format="json")
        run_queued(queue)
        assert sorted(sent_delivery_ids(http_post)) == [first.pk, second.pk]
        queue.reset_mock()

        again = staff_client.post(URL, batch, format="json")
        everything = staff_client.post(
            URL,
            {"filter": {"endpoint_id": endpoint.pk, "status": ["success", "dead"]}},
            format="json",
        )
        run_queued(queue)

        assert again.data["matched"] == 0
        assert again.data["queued"] == []
        assert everything.data["queued"] == []
        assert {s["reason"] for s in everything.data["skipped"]} == {
            SKIP_ALREADY_SUCCEEDED
        }
        queue.assert_not_called()
        assert http_post.call_count == 2

    def test_filters_by_event_type_dedupe_key_and_time(
        self, staff_client, endpoint, other_endpoint, queue
    ):
        now = timezone.now()
        old = make_delivery(endpoint, "failed", event_type="lesson.completed")
        WebhookDelivery._default_manager.filter(pk=old.pk).update(
            created_at=now - timedelta(days=3)
        )
        recent = make_delivery(endpoint, "failed", event_type="lesson.completed")
        make_delivery(endpoint, "failed", event_type="badge.earned")
        key_a = make_delivery(endpoint, "failed", dedupe_key="evt-1")
        key_b = make_delivery(other_endpoint, "dead", dedupe_key="evt-1")

        by_type_and_time = staff_client.post(
            URL,
            {
                "dry_run": True,
                "filter": {
                    "event_type": "lesson.completed",
                    "created_after": (now - timedelta(days=1)).isoformat(),
                },
            },
            format="json",
        )
        by_key = staff_client.post(
            URL, {"dry_run": True, "filter": {"dedupe_key": "evt-1"}}, format="json"
        )
        before = staff_client.post(
            URL,
            {
                "dry_run": True,
                "filter": {
                    "event_type": "lesson.completed",
                    "created_before": (now - timedelta(days=1)).isoformat(),
                },
            },
            format="json",
        )

        assert by_type_and_time.data["queued"] == [recent.pk]
        assert by_key.data["queued"] == [key_a.pk, key_b.pk]
        assert before.data["queued"] == [old.pk]

    def test_limit_takes_the_oldest_and_says_more_are_left(
        self, staff_client, endpoint, queue
    ):
        deliveries = [make_delivery(endpoint, "failed") for _ in range(3)]
        batch = {"filter": {"endpoint_id": endpoint.pk}, "limit": 2}

        first = staff_client.post(URL, batch, format="json")
        second = staff_client.post(URL, batch, format="json")

        assert first.data["matched"] == 3
        assert first.data["truncated"] is True
        assert first.data["queued"] == [deliveries[0].pk, deliveries[1].pk]
        # The first two are queued now, so the next call picks up the rest.
        assert second.data["matched"] == 1
        assert second.data["truncated"] is False
        assert second.data["queued"] == [deliveries[2].pk]

    def test_dry_run_changes_nothing(self, staff_client, endpoint, queue):
        failed = make_delivery(endpoint, "failed")
        done = make_delivery(endpoint, "success")

        res = staff_client.post(
            URL,
            {
                "dry_run": True,
                "filter": {
                    "endpoint_id": endpoint.pk,
                    "status": ["failed", "success"],
                },
            },
            format="json",
        )

        assert res.status_code == 200
        assert res.data["dry_run"] is True
        assert res.data["queued"] == [failed.pk]
        assert res.data["skipped"] == [
            {"id": done.pk, "reason": SKIP_ALREADY_SUCCEEDED}
        ]
        queue.assert_not_called()
        assert reload(failed).status == "failed"
        assert reload(failed).replay_count == 0
        assert replay_events() == []

    def test_inactive_endpoints_are_reported_and_skipped(
        self, staff_client, endpoint, other_endpoint, queue
    ):
        other_endpoint.is_active = False
        other_endpoint.save()
        live = make_delivery(endpoint, "failed")
        off = make_delivery(other_endpoint, "failed")

        res = staff_client.post(
            URL, {"filter": {"event_type": "test.event"}}, format="json"
        )

        assert res.data["queued"] == [live.pk]
        assert res.data["skipped"] == [{"id": off.pk, "reason": SKIP_ENDPOINT_INACTIVE}]
        assert queued_ids(queue) == [live.pk]

    def test_each_replay_is_written_to_the_audit_log(
        self, staff, staff_client, endpoint, queue
    ):
        first = make_delivery(endpoint, "failed")
        second = make_delivery(endpoint, "dead")

        staff_client.post(URL, {"filter": {"endpoint_id": endpoint.pk}}, format="json")

        events = replay_events()
        assert [e.resource_id for e in events] == [str(first.pk), str(second.pk)]
        assert all(e.actor == staff for e in events)
        assert all(e.action == AuditEvent.ACTION_UPDATED for e in events)
        payload = events[1].extra["payload"]
        assert payload["from_status"] == "dead"
        assert payload["replay_count"] == 1
        assert payload["batch"] is True


@pytest.mark.django_db
class TestRequestValidation:
    @pytest.mark.parametrize(
        "body",
        [
            {},
            {"delivery_id": 1, "filter": {"endpoint_id": 1}},
            {"filter": {}},
            {"filter": {"status": ["failed"]}},
            {"filter": {"endpoint_id": 1, "status": []}},
            {"filter": {"endpoint_id": 1, "status": ["lost"]}},
            {"filter": {"endpoint_id": 1}, "limit": 0},
            {"filter": {"endpoint_id": 1}, "limit": MAX_BATCH + 1},
            {
                "filter": {
                    "created_after": "2026-12-02T00:00:00Z",
                    "created_before": "2026-12-01T00:00:00Z",
                }
            },
        ],
    )
    def test_bad_requests_are_rejected(self, body, staff_client, endpoint, queue):
        make_delivery(endpoint, "failed")

        res = staff_client.post(URL, body, format="json")

        assert res.status_code == 400
        queue.assert_not_called()


@pytest.mark.django_db
class TestRateLimit:
    def test_requests_over_the_limit_get_a_429_and_replay_nothing(
        self, monkeypatch, staff, staff_client, endpoint, queue
    ):
        monkeypatch.setattr(
            WebhookReplayRateThrottle, "rate", "2/minute", raising=False
        )
        delivery = make_delivery(endpoint, "failed")
        dry = {"dry_run": True, "filter": {"endpoint_id": endpoint.pk}}

        assert staff_client.post(URL, dry, format="json").status_code == 200
        assert staff_client.post(URL, dry, format="json").status_code == 200
        limited = staff_client.post(URL, {"delivery_id": delivery.pk}, format="json")

        assert limited.status_code == 429
        queue.assert_not_called()
        assert reload(delivery).replay_count == 0

        # The limit is per user.
        colleague = User.objects.create_user(
            username="ops-2", password="pw", is_staff=True
        )
        res = api_client(colleague).post(
            URL, {"delivery_id": delivery.pk}, format="json"
        )
        assert res.status_code == 202


@pytest.mark.django_db
class TestOtherReplayPaths:
    def test_owner_retry_is_flagged_as_a_replay(self, owner, endpoint, http_post):
        delivery = make_delivery(endpoint, "failed")

        res = api_client(owner).post(f"/api/webhooks/deliveries/{delivery.pk}/replay/")

        assert res.status_code == 200
        assert res.data["delivery"]["replay_count"] == 1
        assert res.data["delivery"]["last_replayed_at"] is not None
        assert http_post.call_args.kwargs["headers"]["X-Webhook-Replay"] == "true"

    def test_dead_letter_replay_is_flagged(self, endpoint, queue):
        delivery = make_delivery(endpoint, "dead", attempt_count=5)
        dlq = DeadLetterWebhook._default_manager.create(
            delivery=delivery, reason="HTTP 500"
        )

        assert replay_delivery(dlq.pk) is True

        assert queued_ids(queue) == [delivery.pk]
        assert reload(delivery).replay_count == 1
        dlq.refresh_from_db()
        assert dlq.replayed is True

    def test_dead_letter_replay_skips_a_delivery_that_succeeded_since(
        self, endpoint, queue, http_post
    ):
        # An earlier replay of this dead letter went through. `--all` replays
        # entries that were replayed before, so it meets this one again.
        delivery = make_delivery(endpoint, "success", attempt_count=1)
        dlq = DeadLetterWebhook._default_manager.create(
            delivery=delivery, reason="HTTP 500", replayed=True
        )

        assert replay_delivery(dlq.pk) is False

        run_queued(queue)
        queue.assert_not_called()
        http_post.assert_not_called()
        assert reload(delivery).replay_count == 0

    def test_replay_command_reports_what_it_queued(self, endpoint, queue):
        dead = make_delivery(endpoint, "dead", attempt_count=5)
        done = make_delivery(endpoint, "success", attempt_count=1)
        DeadLetterWebhook._default_manager.create(delivery=dead, reason="HTTP 500")
        DeadLetterWebhook._default_manager.create(
            delivery=done, reason="HTTP 500", replayed=True
        )
        out = StringIO()

        call_command("replay_dead_webhooks", "--all", stdout=out)

        assert "queued 1 of 2" in out.getvalue()
        assert queued_ids(queue) == [dead.pk]
