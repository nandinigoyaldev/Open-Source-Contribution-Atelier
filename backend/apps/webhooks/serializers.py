from rest_framework import serializers

from .models import WebhookDelivery, WebhookDeliveryLog, WebhookEndpoint
from .replay import DEFAULT_BATCH, MAX_BATCH, REPLAYABLE_STATUSES

# The values of WebhookDelivery.status.
DELIVERY_STATUSES = ["pending", "success", "failed", "retrying", "dead"]


class WebhookEndpointSerializer(serializers.ModelSerializer):
    secret = serializers.CharField(write_only=True, required=False)
    is_circuit_open = serializers.SerializerMethodField()
    circuit_state = serializers.SerializerMethodField()

    class Meta:
        model = WebhookEndpoint
        fields = [
            "id",
            "target_url",
            "is_active",
            "events",
            "secret",
            "health_status",
            "consecutive_failure_count",
            "circuit_broken_until",
            "last_failure_reason",
            "failure_threshold",
            "cooldown_seconds",
            "is_circuit_open",
            "circuit_state",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "created_at",
            "updated_at",
            "health_status",
            "consecutive_failure_count",
            "circuit_broken_until",
            "last_failure_reason",
            "is_circuit_open",
            "circuit_state",
        ]

    def get_is_circuit_open(self, obj):
        return obj.is_circuit_open()

    def get_circuit_state(self, obj):
        return getattr(obj, "circuit_state", "CLOSED")

    def create(self, validated_data):
        secret_val = validated_data.pop("secret", None)
        instance = super().create(validated_data)
        if secret_val:
            instance.secret = secret_val
            instance.save()
        return instance

    def update(self, instance, validated_data):
        secret_val = validated_data.pop("secret", None)
        instance = super().update(instance, validated_data)
        if secret_val:
            instance.secret = secret_val
            instance.save()
        return instance


class WebhookDeliveryLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = WebhookDeliveryLog
        fields = ["id", "status_code", "response_body", "key_id", "attempted_at"]
        read_only_fields = [
            "id",
            "status_code",
            "response_body",
            "key_id",
            "attempted_at",
        ]


class WebhookDeliverySerializer(serializers.ModelSerializer):
    logs = WebhookDeliveryLogSerializer(many=True, read_only=True)

    class Meta:
        model = WebhookDelivery
        fields = [
            "id",
            "event_type",
            "payload",
            "status",
            "status_code",
            "response_body",
            "replay_count",
            "last_replayed_at",
            "created_at",
            "logs",
        ]
        read_only_fields = [
            "id",
            "event_type",
            "payload",
            "status",
            "status_code",
            "response_body",
            "replay_count",
            "last_replayed_at",
            "created_at",
            "logs",
        ]


class WebhookReplayFilterSerializer(serializers.Serializer):
    """Which deliveries a batch replay picks up. Every given field must match."""

    endpoint_id = serializers.IntegerField(min_value=1, required=False)
    event_type = serializers.CharField(max_length=128, required=False)
    # The dedupe_key a caller passed to dispatch_event: one logical event,
    # across every endpoint it was sent to.
    dedupe_key = serializers.CharField(max_length=128, required=False)
    status = serializers.ListField(
        child=serializers.ChoiceField(choices=DELIVERY_STATUSES),
        allow_empty=False,
        required=False,
        default=lambda: list(REPLAYABLE_STATUSES),
        help_text=(
            "Statuses to match, failed and dead by default. Other statuses can be "
            "listed to see them in the report, but are never sent again."
        ),
    )
    created_after = serializers.DateTimeField(required=False)
    created_before = serializers.DateTimeField(required=False)

    NARROWING_FIELDS = (
        "endpoint_id",
        "event_type",
        "dedupe_key",
        "created_after",
        "created_before",
    )

    def validate(self, attrs):
        # A batch must be narrowed down: every failed delivery of every
        # endpoint is almost never what a person means to send again.
        if not any(attrs.get(name) for name in self.NARROWING_FIELDS):
            raise serializers.ValidationError(
                "Narrow the batch with at least one of: "
                + ", ".join(self.NARROWING_FIELDS)
                + "."
            )
        after, before = attrs.get("created_after"), attrs.get("created_before")
        if after and before and after >= before:
            raise serializers.ValidationError(
                "created_after must be earlier than created_before."
            )
        return attrs


class WebhookReplayRequestSerializer(serializers.Serializer):
    """Replay one delivery (``delivery_id``) or a filtered batch (``filter``)."""

    delivery_id = serializers.IntegerField(min_value=1, required=False)
    filter = WebhookReplayFilterSerializer(required=False)
    limit = serializers.IntegerField(
        min_value=1,
        max_value=MAX_BATCH,
        default=DEFAULT_BATCH,
        help_text="Most deliveries a batch takes, oldest first.",
    )
    dry_run = serializers.BooleanField(
        default=False, help_text="Only report what would be replayed."
    )

    def validate(self, attrs):
        if ("delivery_id" in attrs) == ("filter" in attrs):
            raise serializers.ValidationError(
                "Send either delivery_id (one delivery) or filter (a batch), not both."
            )
        return attrs
