from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import serializers

from .models import Organization, OrganizationInvitation, OrganizationMembership

User = get_user_model()


class OrganizationMembershipSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = OrganizationMembership
        fields = ["id", "user", "username", "role", "joined_at"]
        read_only_fields = ["id", "joined_at"]


class OrganizationSerializer(serializers.ModelSerializer):
    my_role = serializers.SerializerMethodField()
    member_count = serializers.SerializerMethodField()

    class Meta:
        model = Organization
        fields = [
            "id",
            "name",
            "slug",
            "description",
            "is_enterprise",
            "schema_name",
            "my_role",
            "member_count",
        ]
        read_only_fields = ["id", "schema_name"]

    def get_my_role(self, obj):
        request = self.context.get("request")
        if not request or not request.user or not request.user.is_authenticated:
            return None
        membership = obj.memberships.filter(user=request.user).first()
        return membership.role if membership else None

    def get_member_count(self, obj):
        return obj.memberships.count()


class OrganizationInvitationSerializer(serializers.ModelSerializer):
    organization_name = serializers.CharField(
        source="organization.name", read_only=True
    )
    invited_by_username = serializers.CharField(
        source="invited_by.username", read_only=True
    )
    signed_token = serializers.SerializerMethodField()

    class Meta:
        model = OrganizationInvitation
        fields = [
            "id",
            "organization",
            "organization_name",
            "email",
            "role",
            "invited_by",
            "invited_by_username",
            "status",
            "expires_at",
            "created_at",
            "accepted_at",
            "signed_token",
        ]
        read_only_fields = [
            "id",
            "organization",
            "organization_name",
            "invited_by",
            "invited_by_username",
            "status",
            "expires_at",
            "created_at",
            "accepted_at",
            "signed_token",
        ]

    def get_signed_token(self, obj) -> str:
        return obj.generate_signed_token()


class OrganizationInvitationCreateSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(required=True)
    role = serializers.ChoiceField(
        choices=OrganizationMembership.ROLE_CHOICES,
        default=OrganizationMembership.ROLE_MEMBER,
    )

    class Meta:
        model = OrganizationInvitation
        fields = ["email", "role"]

    def validate_email(self, value: str) -> str:
        return value.lower().strip()

    def validate(self, attrs):
        email = attrs.get("email")
        role = attrs.get("role", OrganizationMembership.ROLE_MEMBER)
        organization = self.context.get("organization")
        request = self.context.get("request")

        if not organization:
            raise serializers.ValidationError("Organization context is required.")

        # Check role permission hierarchy:
        if request and request.user and request.user.is_authenticated:
            from apps.core.permissions import get_cached_organization_role

            actor_role = get_cached_organization_role(request.user.id, organization.id)
            if (
                actor_role != OrganizationMembership.ROLE_OWNER
                and role == OrganizationMembership.ROLE_OWNER
            ):
                raise serializers.ValidationError(
                    {"role": "Only organization owners can invite new owners."}
                )

        # Check if user with this email is already a member:
        existing_user = User.objects.filter(email__iexact=email).first()
        if (
            existing_user
            and OrganizationMembership.objects.filter(
                organization=organization, user=existing_user
            ).exists()
        ):
            raise serializers.ValidationError(
                {
                    "email": "A user with this email is already a member of this organization."
                }
            )

        # Check for active pending invitation:
        active_invitation = OrganizationInvitation.objects.filter(
            organization=organization,
            email__iexact=email,
            status=OrganizationInvitation.STATUS_PENDING,
            expires_at__gt=timezone.now(),
        ).first()
        if active_invitation:
            raise serializers.ValidationError(
                {
                    "email": (
                        "An active pending invitation already exists for this email. "
                        "Use the resend action to send a new invitation link."
                    )
                }
            )

        return attrs


class OrganizationInvitationVerifySerializer(serializers.Serializer):
    invitation_id = serializers.IntegerField(read_only=True)
    organization_id = serializers.IntegerField(read_only=True)
    organization_name = serializers.CharField(read_only=True)
    email = serializers.EmailField(read_only=True)
    role = serializers.CharField(read_only=True)
    invited_by_username = serializers.CharField(read_only=True)
    expires_at = serializers.DateTimeField(read_only=True)
    status = serializers.CharField(read_only=True)


class OrganizationInvitationTokenSerializer(serializers.Serializer):
    token = serializers.CharField(required=True, trim_whitespace=True)


OrganizationInvitationAcceptSerializer = OrganizationInvitationTokenSerializer
