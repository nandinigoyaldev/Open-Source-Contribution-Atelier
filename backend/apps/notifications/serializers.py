from rest_framework import serializers

from .models import Notification, PushSubscription

MAX_BULK_NOTIFICATION_IDS = 500


class NotificationIdField(serializers.IntegerField):
    def to_internal_value(self, data):
        if type(data) is not int:
            self.fail("invalid")
        return super().to_internal_value(data)


class BulkMarkReadSerializer(serializers.Serializer):
    ids = serializers.ListField(
        child=NotificationIdField(min_value=1, max_value=2**63 - 1),
        allow_empty=False,
        max_length=MAX_BULK_NOTIFICATION_IDS,
        required=False,
    )
    all_unread = serializers.BooleanField(required=False)

    def to_internal_value(self, data):
        if not isinstance(data, dict):
            raise serializers.ValidationError(
                {"non_field_errors": ["Expected a JSON object."]}
            )
        if set(data) - {"ids", "all_unread"}:
            raise serializers.ValidationError(
                {"non_field_errors": ["Unknown fields are not allowed."]}
            )
        if ("ids" in data) == ("all_unread" in data):
            raise serializers.ValidationError(
                {"non_field_errors": ["Provide either ids or all_unread."]}
            )
        if "all_unread" in data and data["all_unread"] is not True:
            raise serializers.ValidationError({"all_unread": "Must be true."})
        return super().to_internal_value(data)


class NotificationSerializer(serializers.ModelSerializer):
    sender_username = serializers.CharField(
        source="sender.username", read_only=True, allow_null=True
    )

    class Meta:
        model = Notification
        fields = [
            "id",
            "notif_type",
            "title",
            "message",
            "is_read",
            "created_at",
            "sender_username",
            "meta",
        ]


class PushSubscriptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = PushSubscription
        fields = ["endpoint", "p256dh", "auth"]
