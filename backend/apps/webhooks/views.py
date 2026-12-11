import json
from typing import cast

import requests
from django.utils import timezone
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.admin_events import record_admin_event, target_type_for
from apps.audit.models import AuditEvent
from apps.core.permissions import IsStaffMember
from apps.core.throttling import SlidingWindowUserThrottle

from .models import WebhookDelivery, WebhookEndpoint
from .replay import (
    SKIP_ENQUEUE_FAILED,
    WEBHOOK_DELIVERY_REPLAYED,
    build_batch_queryset,
    claim_for_replay,
    mark_dead_letter_replayed,
    replay_delivery_later,
    replay_skip_reason,
)
from .serializers import (
    WebhookDeliverySerializer,
    WebhookEndpointSerializer,
    WebhookReplayRequestSerializer,
)
from .services.safe_client import SafeHTTPClient, SSRFProtectionError
from .tasks import deliver_webhook, enqueue_delivery
from .throttles import WebhookReplayRateThrottle


class WebhookEndpointViewSet(viewsets.ModelViewSet):
    serializer_class = WebhookEndpointSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return WebhookEndpoint.objects.filter(user=self.request.user).order_by(
            "-created_at"
        )

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        instance = serializer.instance
        data = serializer.data
        if instance and hasattr(instance, "_raw_secret") and instance._raw_secret:
            data["secret"] = instance._raw_secret
        headers = self.get_success_headers(data)
        return Response(data, status=status.HTTP_201_CREATED, headers=headers)

    @action(detail=True, methods=["post"], url_path="rotate")
    def rotate(self, request, pk=None):
        endpoint = self.get_object()

        # Shift active secret to old secret
        endpoint.encrypted_old_secret = endpoint.encrypted_secret
        endpoint.old_secret_expires_at = timezone.now() + timezone.timedelta(hours=24)

        from .models import generate_secret

        new_secret = generate_secret()
        endpoint.secret = new_secret
        endpoint.save()

        return Response(
            {
                "status": "success",
                "message": "Webhook secret rotated successfully. The old secret remains valid for 24 hours.",
                "secret": new_secret,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="reset-circuit")
    def reset_circuit(self, request, pk=None):
        """
        Manually resets the endpoint circuit breaker back to healthy state.
        """
        endpoint = self.get_object()
        endpoint.reset_circuit()
        return Response(
            {
                "status": "success",
                "message": "Webhook endpoint circuit breaker has been reset to healthy.",
                "health_status": endpoint.health_status,
                "consecutive_failure_count": endpoint.consecutive_failure_count,
                "circuit_broken_until": endpoint.circuit_broken_until,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="test")
    def test_endpoint(self, request, pk=None):
        """
        Triggers a test ping webhook event payload to verify endpoint connectivity.
        """
        endpoint = self.get_object()
        ping_payload = {
            "event": "ping",
            "message": "Webhook connection test from Open Source Contribution Atelier",
            "timestamp": timezone.now().isoformat(),
            "endpoint_id": str(endpoint.id),
        }

        delivery = WebhookDelivery.objects.create(
            endpoint=endpoint,
            event_type="ping",
            payload=ping_payload,
            status="pending",
            attempt_count=0,
        )

        try:
            # Trigger immediate delivery attempt
            deliver_webhook(delivery.id, attempt=1)
            delivery.refresh_from_db()
        except (json.JSONDecodeError, KeyError, ValidationError) as e:
            delivery.status = "failed"
            delivery.response_body = str(e)
            delivery.save()
            return Response(
                {
                    "error": "Invalid webhook payload or processing error",
                    "details": str(e),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            delivery.status = "failed"
            delivery.response_body = str(e)
            delivery.save()
            return Response(
                {
                    "error": "Internal server error during webhook delivery",
                    "details": str(e),
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        serializer = WebhookDeliverySerializer(delivery)
        return Response(
            {
                "message": f"Test ping sent to {endpoint.target_url}",
                "delivery": serializer.data,
            },
            status=status.HTTP_200_OK,
        )


class WebhookDeliveryViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = WebhookDeliverySerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return WebhookDelivery.objects.filter(
            endpoint__user=self.request.user
        ).order_by("-created_at")

    @action(detail=True, methods=["post"], url_path="replay")
    def replay(self, request, pk=None):
        """
        Retry a failed delivery.

        Only the owner of the endpoint can do this (other users get a 404, same
        as for the rest of this viewset). Only a delivery that is ``failed`` or
        ``dead`` can be retried; anything else, including one that is already
        being retried, is a 409.
        """
        delivery = self.get_object()

        # Claim the delivery with one conditional UPDATE. Two clicks (or two
        # tabs) at the same time cannot both pass this, so only one request
        # sends the webhook and the other gets a 409.
        claimed = claim_for_replay(delivery.pk, request.user)
        if not claimed:
            delivery.refresh_from_db()
            return Response(
                {
                    "error": (
                        f"Delivery {delivery.id} is {delivery.status}. "
                        "Only failed or dead deliveries can be retried."
                    ),
                    "status": delivery.status,
                },
                status=status.HTTP_409_CONFLICT,
            )

        mark_dead_letter_replayed(delivery.pk)
        delivery.refresh_from_db()

        try:
            deliver_webhook(delivery.id, attempt=1)
            delivery.refresh_from_db()
        except (json.JSONDecodeError, KeyError, ValidationError) as e:
            delivery.status = "failed"
            delivery.response_body = str(e)
            delivery.save()
            return Response(
                {
                    "error": "Invalid webhook payload or processing error",
                    "details": str(e),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except Exception as e:
            delivery.status = "failed"
            delivery.response_body = str(e)
            delivery.save()
            return Response(
                {
                    "error": "Internal server error during webhook delivery",
                    "details": str(e),
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        serializer = self.get_serializer(delivery)
        return Response(
            {
                "message": f"Delivery {delivery.id} replayed successfully.",
                "delivery": serializer.data,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=["get"])
    def health(self, request):
        """
        Returns the failed delivery ratio over the last 24 hours.
        """
        twenty_four_hours_ago = timezone.now() - timezone.timedelta(hours=24)
        recent_deliveries = self.get_queryset().filter(
            created_at__gte=twenty_four_hours_ago
        )
        total = recent_deliveries.count()

        if total == 0:
            return Response({"failed_ratio": 0.0, "total": 0, "failed": 0})

        failed = recent_deliveries.filter(
            status__in=["failed", "dead", "retrying"]
        ).count()
        ratio = round((failed / total) * 100, 2)

        return Response({"failed_ratio": ratio, "total": total, "failed": failed})


from .security import build_signature_headers, serialize_payload


class AdminWebhookReplayView(APIView):
    """
    POST /api/webhooks/admin/replay/

    Send webhook deliveries again, for staff only. See docs/WEBHOOKS.md.

    * ``{"delivery_id": 12}`` replays one delivery (``404`` if there is no such
      delivery, ``409`` with the reason if it cannot be replayed, ``503`` if
      the task queue refused it).
    * ``{"filter": {...}, "limit": 50}`` replays the oldest matching deliveries,
      at most ``MAX_BATCH`` per request (see ``WebhookReplayRequestSerializer``).
    * ``"dry_run": true`` only reports what would be replayed.

    A delivery that already succeeded, or still has a send queued, is listed
    under ``skipped`` and nothing is sent for it. A replay goes out with
    ``X-Webhook-Replay: true`` and the same ``X-Webhook-Delivery-Id``, and each
    one is written to the admin audit log. Requests are rate limited per user.
    """

    permission_classes = [IsStaffMember]
    # The user's normal hourly budget, plus the tighter replay limit.
    throttle_classes = [SlidingWindowUserThrottle, WebhookReplayRateThrottle]

    def post(self, request):
        serializer = WebhookReplayRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = cast(dict, serializer.validated_data)
        dry_run = data["dry_run"]
        delivery_id = data.get("delivery_id")

        if delivery_id is not None:
            delivery = (
                WebhookDelivery.objects.select_related("endpoint")
                .filter(pk=delivery_id)
                .first()
            )
            if delivery is None:
                raise NotFound(f"Delivery {delivery_id} not found.")
            deliveries, matched = [delivery], 1
        else:
            queryset = build_batch_queryset(data["filter"])
            matched = queryset.count()
            deliveries = list(queryset[: data["limit"]])

        queued, skipped = [], []
        for delivery in deliveries:
            if dry_run:
                reason = replay_skip_reason(delivery)
            else:
                reason = replay_delivery_later(
                    delivery, actor=request.user, enqueue=enqueue_delivery
                )
            if reason is not None:
                skipped.append({"id": delivery.pk, "reason": reason})
                continue
            queued.append(delivery.pk)
            if not dry_run:
                self._audit(request, delivery, batch=delivery_id is None)

        body = {
            "dry_run": dry_run,
            "matched": matched,
            "truncated": matched > len(deliveries),
            "queued": queued,
            "skipped": skipped,
        }
        if delivery_id is not None and not queued:
            reason = skipped[0]["reason"]
            body["error"] = f"Delivery {delivery_id} was not replayed: {reason}."
            # The queue being down is our problem, not a conflict with the
            # delivery's state, and nothing was changed: it can be retried.
            if reason == SKIP_ENQUEUE_FAILED:
                return Response(body, status=status.HTTP_503_SERVICE_UNAVAILABLE)
            return Response(body, status=status.HTTP_409_CONFLICT)
        return Response(
            body, status=status.HTTP_200_OK if dry_run else status.HTTP_202_ACCEPTED
        )

    @staticmethod
    def _audit(request, delivery, batch):
        # ``delivery`` is the row as read before the replay was claimed.
        record_admin_event(
            operation=WEBHOOK_DELIVERY_REPLAYED,
            action=AuditEvent.ACTION_UPDATED,
            target_type=target_type_for(WebhookDelivery),
            target_id=delivery.pk,
            request=request,
            payload={
                "endpoint_id": delivery.endpoint.pk,
                "event_type": delivery.event_type,
                "from_status": delivery.status,
                "replay_count": delivery.replay_count + 1,
                "batch": batch,
            },
            summary=f"Replayed webhook delivery #{delivery.pk}",
        )


class TestWebhookView(APIView):
    """
    POST /api/webhooks/test/ or /api/webhooks/test
    Sends a test event to a given endpoint URL with HMAC-SHA256 signature without persisting a delivery.
    """

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        url = request.data.get("url") or request.data.get("target_url")
        if not url:
            return Response(
                {"error": "Endpoint url is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        secret = request.data.get("secret") or "test_webhook_secret_key"
        event_type = request.data.get("event", "test.ping")
        payload = request.data.get(
            "payload",
            {
                "event": event_type,
                "message": "Ephemeral test ping from Open Source Contribution Atelier",
                "timestamp": timezone.now().isoformat(),
            },
        )

        body = serialize_payload(payload)
        headers = {
            "Content-Type": "application/json",
            "X-Webhook-Event": event_type,
        }
        headers.update(build_signature_headers(secret, body))

        try:
            resp = SafeHTTPClient.post(url, data=body, headers=headers, timeout=5)
            return Response(
                {
                    "success": 200 <= resp.status_code < 300,
                    "status_code": resp.status_code,
                    "response_body": resp.text[:1000],
                },
                status=status.HTTP_200_OK,
            )
        except SSRFProtectionError as exc:
            return Response(
                {
                    "success": False,
                    "error": f"SSRF Protection blocked destination URL: {exc!s}",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        except requests.exceptions.RequestException as exc:
            return Response(
                {
                    "success": False,
                    "error": str(exc),
                },
                status=status.HTTP_200_OK,
            )


from django.conf import settings

from .security import (
    audit_verification,
    check_signature,
    get_signing_keys,
    rejection_response,
)


class GitHubWebhookView(APIView):
    """
    POST /api/webhooks/github/ or /api/webhooks/github
    GitHub Webhook Ingestion Endpoint.
    Validates the X-Hub-Signature-256 HMAC header. GitHub itself sends no timestamp,
    so payload-only signatures are accepted here. If the sender does add an
    X-Webhook-Timestamp it must be inside the tolerance window.
    """

    permission_classes = [permissions.AllowAny]
    authentication_classes = []

    def post(self, request, *args, **kwargs):
        signature = (
            request.META.get("HTTP_X_WEBHOOK_SIGNATURE_V2")
            or request.META.get("HTTP_X_HUB_SIGNATURE_256")
            or request.META.get("HTTP_X_WEBHOOK_SIGNATURE")
            or request.META.get("HTTP_X_SIGNATURE")
        )
        if not signature:
            return Response(
                {"error": "Missing X-Hub-Signature-256 header"},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        keys = get_signing_keys(dev_fallback=False)
        gh_secret = getattr(settings, "GITHUB_WEBHOOK_SECRET", None) or getattr(
            settings, "WEBHOOK_SECRET", None
        )
        if gh_secret:
            keys.append((None, gh_secret))
        if not keys:
            keys = get_signing_keys()
        if not keys:
            return Response(
                {"error": "Configuration error: no webhook signing key"},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        result = check_signature(
            keys,
            request.body,
            signature,
            timestamp=(
                request.META.get("HTTP_X_WEBHOOK_TIMESTAMP")
                or request.META.get("HTTP_X_TIMESTAMP")
                or request.META.get("HTTP_X_GITHUB_TIMESTAMP")
            ),
            key_id=request.META.get("HTTP_X_WEBHOOK_KEY_ID"),
            # GitHub's own deliveries are payload-only by design.
            allow_legacy=True,
        )
        audit_verification(result, request, source="github_webhook")
        event_type = request.META.get("HTTP_X_GITHUB_EVENT", "ping")
        delivery_id = request.META.get("HTTP_X_GITHUB_DELIVERY", "")

        from apps.webhooks.services.inbound_processor import process_inbound_webhook

        try:
            payload = json.loads(request.body.decode("utf-8")) if request.body else {}
        except Exception:
            payload = {}

        raw_ts = request.META.get("HTTP_X_WEBHOOK_TIMESTAMP") or request.META.get(
            "HTTP_X_GITHUB_TIMESTAMP"
        )
        event_timestamp = None
        if raw_ts:
            try:
                import datetime

                event_timestamp = datetime.datetime.fromtimestamp(
                    float(raw_ts), tz=datetime.timezone.utc
                )
            except Exception:
                pass

        if not result.ok:
            code, message = rejection_response(result, "Invalid webhook signature")
            process_inbound_webhook(
                provider="github",
                event_id=delivery_id,
                event_type=event_type,
                payload=payload,
                signature_valid=False,
                event_timestamp=event_timestamp,
            )
            return Response({"error": message}, status=code)

        ack, outcome, event_record = process_inbound_webhook(
            provider="github",
            event_id=delivery_id,
            event_type=event_type,
            payload=payload,
            signature_valid=True,
            event_timestamp=event_timestamp,
            out_of_order_policy="reject",
        )

        if outcome == "duplicate_acknowledged":
            return Response(
                {
                    "status": "duplicate_acknowledged",
                    "message": "Webhook already received and acknowledged",
                    "event": event_type,
                    "delivery_id": delivery_id,
                },
                status=status.HTTP_200_OK,
            )

        if outcome == "out_of_order_rejected":
            return Response(
                {
                    "status": "rejected",
                    "error": "Out-of-order webhook delivery rejected",
                    "event": event_type,
                    "delivery_id": delivery_id,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "status": "success",
                "message": "GitHub webhook received",
                "event": event_type,
                "delivery_id": delivery_id,
            },
            status=status.HTTP_200_OK,
        )
