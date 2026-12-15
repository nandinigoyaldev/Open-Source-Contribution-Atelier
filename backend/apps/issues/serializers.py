from rest_framework import serializers

from apps.issues.models import IssueReport


class IssueReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = IssueReport
        fields = [
            "id",
            "title",
            "description",
            "issue_type",
            "status",
            "url_path",
            "user",
            "image",
            "is_verified",
            "created_at",
            "updated_at",
        ]

        read_only_fields = ["id", "user", "is_verified", "created_at", "updated_at"]

    def create(self, validated_data):
        request = self.context.get("request")
        if request and hasattr(request, "user") and request.user.is_authenticated:
            validated_data["user"] = request.user
        return super().create(validated_data)


from apps.issues.models import Bounty, BountySubmission


class BountySerializer(serializers.ModelSerializer):
    claimed_by_username = serializers.CharField(
        source="claimed_by.username", read_only=True
    )

    class Meta:
        model = Bounty
        fields = [
            "id",
            "title",
            "description",
            "xp_reward",
            "status",
            "claimed_by",
            "claimed_by_username",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]


class BountySubmissionSerializer(serializers.ModelSerializer):
    class Meta:
        model = BountySubmission
        fields = [
            "id",
            "bounty",
            "user",
            "code_patch",
            "status",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "user", "status", "created_at", "updated_at"]


class DuplicateCheckRequestSerializer(serializers.Serializer):
    title = serializers.CharField(required=False, allow_blank=True, default="")
    description = serializers.CharField(required=False, allow_blank=True, default="")
    body = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs):
        title = (attrs.get("title") or "").strip()
        description = (attrs.get("description") or "").strip()
        body = (attrs.get("body") or "").strip()
        if not title and not description and not body:
            raise serializers.ValidationError(
                "Provide a title or description to check for duplicate issues."
            )
        return attrs


class SimilarIssueMatchSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    title = serializers.CharField()
    status = serializers.CharField()
    issue_type = serializers.CharField()
    url = serializers.CharField()
    url_path = serializers.CharField(allow_blank=True)
    similarity = serializers.FloatField()
    matched_tokens = serializers.ListField(child=serializers.CharField())
    created_at = serializers.DateTimeField(allow_null=True)


class DuplicateCheckResponseSerializer(serializers.Serializer):
    has_duplicates = serializers.BooleanField()
    matches = SimilarIssueMatchSerializer(many=True)
