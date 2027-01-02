from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.admin_events import record_admin_event
from apps.core.permissions import (
    IsMembershipOrgAdminOrOwner,
    IsOrganizationAdminOrOwner,
    get_cached_organization_role,
)

from .models import (
    Organization,
    OrganizationAuditLog,
    OrganizationInvitation,
    OrganizationMembership,
)
from .permissions import IsInvitationOrgAdminOrOwner
from .serializers import (
    OrganizationInvitationAcceptSerializer,
    OrganizationInvitationCreateSerializer,
    OrganizationInvitationSerializer,
    OrganizationInvitationTokenSerializer,
    OrganizationInvitationVerifySerializer,
    OrganizationMembershipSerializer,
    OrganizationSerializer,
)


class OrganizationViewSet(viewsets.ModelViewSet):
    serializer_class = OrganizationSerializer
    permission_classes = [IsAuthenticated, IsOrganizationAdminOrOwner]

    def get_queryset(self):
        # Only return organizations the requesting user actually belongs
        # to — previously this returned Organization.objects.all() to any
        # authenticated user regardless of membership.
        return Organization.objects.filter(
            memberships__user=self.request.user
        ).distinct()

    def perform_create(self, serializer):
        organization = serializer.save()
        OrganizationMembership.objects.create(
            organization=organization,
            user=self.request.user,
            role=OrganizationMembership.ROLE_OWNER,
        )
        OrganizationAuditLog.objects.create(
            organization_id=organization.id,
            organization_name=organization.name,
            actor=self.request.user,
            action=OrganizationAuditLog.ACTION_CREATED,
            changes={
                "name": organization.name,
                "description": organization.description,
            },
        )

    def perform_update(self, serializer):
        before = {
            "name": serializer.instance.name,
            "description": serializer.instance.description,
        }
        organization = serializer.save()
        after = {"name": organization.name, "description": organization.description}
        OrganizationAuditLog.objects.create(
            organization_id=organization.id,
            organization_name=organization.name,
            actor=self.request.user,
            action=OrganizationAuditLog.ACTION_UPDATED,
            changes={"before": before, "after": after},
        )

    def perform_destroy(self, instance):
        # Prevent deleting an organization that would leave it with zero
        # owners accidentally through some future bulk-role-change flow;
        # for a direct delete by an owner/admin this is just a safety net
        # and an audit record.
        OrganizationAuditLog.objects.create(
            organization_id=instance.id,
            organization_name=instance.name,
            actor=self.request.user,
            action=OrganizationAuditLog.ACTION_DELETED,
            changes={"name": instance.name},
        )
        # Cascade delete: Organization -> OrganizationMembership rows are
        # removed automatically via on_delete=CASCADE on the FK.
        instance.delete()


class OrganizationMembershipViewSet(viewsets.ModelViewSet):
    """
    Nested under /api/organizations/<organization_pk>/members/.
    Lets owners/admins add, remove, and change the role of members.
    """

    serializer_class = OrganizationMembershipSerializer
    permission_classes = [IsAuthenticated, IsMembershipOrgAdminOrOwner]

    def get_queryset(self):
        return OrganizationMembership.objects.filter(
            organization_id=self.kwargs["organization_pk"]
        ).select_related("user")

    def perform_create(self, serializer):
        organization_id = self.kwargs["organization_pk"]
        membership = serializer.save(organization_id=organization_id)
        OrganizationAuditLog.objects.create(
            organization_id=organization_id,
            organization_name=membership.organization.name,
            actor=self.request.user,
            action=OrganizationAuditLog.ACTION_MEMBER_ADDED,
            changes={"user": membership.user_id, "role": membership.role},
        )

    def perform_update(self, serializer):
        before_role = serializer.instance.role
        after_role = serializer.validated_data.get("role", before_role)

        if (
            before_role == OrganizationMembership.ROLE_OWNER
            and after_role != OrganizationMembership.ROLE_OWNER
        ):
            remaining_owners = (
                OrganizationMembership.objects.filter(
                    organization=serializer.instance.organization,
                    role=OrganizationMembership.ROLE_OWNER,
                )
                .exclude(pk=serializer.instance.pk)
                .count()
            )
            if remaining_owners == 0:
                raise PermissionDenied(
                    "Cannot remove the last owner of an organization."
                )

        membership = serializer.save()
        OrganizationAuditLog.objects.create(
            organization_id=membership.organization_id,
            organization_name=membership.organization.name,
            actor=self.request.user,
            action=OrganizationAuditLog.ACTION_MEMBER_ROLE_CHANGED,
            changes={
                "user": membership.user_id,
                "before_role": before_role,
                "after_role": membership.role,
            },
        )

    def perform_destroy(self, instance):
        # Don't allow removing the last owner of an organization — that
        # would leave it ownerless.
        if instance.role == OrganizationMembership.ROLE_OWNER:
            remaining_owners = (
                OrganizationMembership.objects.filter(
                    organization=instance.organization,
                    role=OrganizationMembership.ROLE_OWNER,
                )
                .exclude(pk=instance.pk)
                .count()
            )
            if remaining_owners == 0:
                raise PermissionDenied(
                    "Cannot remove the last owner of an organization."
                )

        OrganizationAuditLog.objects.create(
            organization_id=instance.organization_id,
            organization_name=instance.organization.name,
            actor=self.request.user,
            action=OrganizationAuditLog.ACTION_MEMBER_REMOVED,
            changes={"user": instance.user_id, "role": instance.role},
        )
        instance.delete()


class OrganizationInvitationViewSet(viewsets.ModelViewSet):
    """
    Nested under /api/organizations/<organization_pk>/invitations/.
    Allows organization owners and admins to list, issue, resend, and cancel invitations.
    """

    permission_classes = [IsAuthenticated, IsInvitationOrgAdminOrOwner]

    def get_queryset(self):
        org_id = self.kwargs["organization_pk"]
        qs = OrganizationInvitation.objects.filter(
            organization_id=org_id
        ).select_related("organization", "invited_by")
        status_filter = self.request.query_params.get("status")
        if status_filter:
            qs = qs.filter(status=status_filter.lower())
        return qs

    def get_serializer_class(self):
        if self.action == "create":
            return OrganizationInvitationCreateSerializer
        return OrganizationInvitationSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        org_id = self.kwargs.get("organization_pk")
        if org_id:
            context["organization"] = Organization.objects.filter(id=org_id).first()
        return context

    def perform_create(self, serializer):
        organization_id = self.kwargs["organization_pk"]
        organization = Organization.objects.get(id=organization_id)
        invitation = serializer.save(
            organization=organization,
            invited_by=self.request.user,
        )

        # Trigger single-use signed notification email
        invitation.send_notification_email()

        # Audit logs:
        OrganizationAuditLog.objects.create(
            organization_id=organization_id,
            organization_name=organization.name,
            actor=self.request.user,
            action=OrganizationAuditLog.ACTION_INVITATION_CREATED,
            changes={
                "invitation_id": invitation.id,
                "email": invitation.email,
                "role": invitation.role,
                "expires_at": invitation.expires_at.isoformat(),
            },
        )
        record_admin_event(
            operation="organization.invitation_created",
            action="created",
            target_type="organizations.organizationinvitation",
            target_id=invitation.id,
            request=self.request,
            payload={
                "organization_id": organization_id,
                "email": invitation.email,
                "role": invitation.role,
            },
            summary=f"Created invitation #{invitation.id} for {invitation.email} to {organization.name}",
        )

    @action(detail=True, methods=["post"])
    def resend(self, request, organization_pk=None, pk=None):
        invitation = self.get_object()
        actor_role = get_cached_organization_role(
            request.user.id, invitation.organization_id
        )

        # Enforce role hierarchy: only owner can manage owner invitations
        if (
            invitation.role == OrganizationMembership.ROLE_OWNER
            and actor_role != OrganizationMembership.ROLE_OWNER
        ):
            raise PermissionDenied(
                "Only organization owners can manage owner invitations."
            )

        if invitation.status in (
            OrganizationInvitation.STATUS_ACCEPTED,
            OrganizationInvitation.STATUS_CANCELLED,
        ):
            raise ValidationError(
                {
                    "detail": f"Cannot resend an invitation with status '{invitation.status}'."
                }
            )

        import secrets
        from datetime import timedelta

        from django.conf import settings

        invitation.token = secrets.token_urlsafe(32)
        expiry_days = getattr(settings, "ORGANIZATION_INVITATION_EXPIRY_DAYS", 7)
        invitation.expires_at = timezone.now() + timedelta(days=expiry_days)
        invitation.status = OrganizationInvitation.STATUS_PENDING
        invitation.save(update_fields=["token", "expires_at", "status", "updated_at"])

        invitation.send_notification_email()

        OrganizationAuditLog.objects.create(
            organization_id=invitation.organization_id,
            organization_name=invitation.organization.name,
            actor=request.user,
            action=OrganizationAuditLog.ACTION_INVITATION_RESENT,
            changes={
                "invitation_id": invitation.id,
                "email": invitation.email,
                "expires_at": invitation.expires_at.isoformat(),
            },
        )
        record_admin_event(
            operation="organization.invitation_resent",
            action="updated",
            target_type="organizations.organizationinvitation",
            target_id=invitation.id,
            request=request,
            payload={
                "organization_id": invitation.organization_id,
                "email": invitation.email,
            },
            summary=f"Resent invitation #{invitation.id} to {invitation.email}",
        )

        return Response(
            OrganizationInvitationSerializer(
                invitation, context={"request": request}
            ).data,
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"])
    def cancel(self, request, organization_pk=None, pk=None):
        invitation = self.get_object()
        actor_role = get_cached_organization_role(
            request.user.id, invitation.organization_id
        )

        # Enforce role hierarchy: only owner can manage owner invitations
        if (
            invitation.role == OrganizationMembership.ROLE_OWNER
            and actor_role != OrganizationMembership.ROLE_OWNER
        ):
            raise PermissionDenied(
                "Only organization owners can manage owner invitations."
            )

        if invitation.status != OrganizationInvitation.STATUS_PENDING:
            raise ValidationError(
                {
                    "detail": f"Cannot cancel invitation with status '{invitation.status}'."
                }
            )

        invitation.status = OrganizationInvitation.STATUS_CANCELLED
        invitation.save(update_fields=["status", "updated_at"])

        OrganizationAuditLog.objects.create(
            organization_id=invitation.organization_id,
            organization_name=invitation.organization.name,
            actor=request.user,
            action=OrganizationAuditLog.ACTION_INVITATION_CANCELLED,
            changes={
                "invitation_id": invitation.id,
                "email": invitation.email,
                "role": invitation.role,
            },
        )
        record_admin_event(
            operation="organization.invitation_cancelled",
            action="deleted",
            target_type="organizations.organizationinvitation",
            target_id=invitation.id,
            request=request,
            payload={
                "organization_id": invitation.organization_id,
                "email": invitation.email,
            },
            summary=f"Cancelled invitation #{invitation.id} for {invitation.email}",
        )

        return Response(
            OrganizationInvitationSerializer(
                invitation, context={"request": request}
            ).data,
            status=status.HTTP_200_OK,
        )

    def perform_destroy(self, instance):
        actor_role = get_cached_organization_role(
            self.request.user.id, instance.organization_id
        )
        if (
            instance.role == OrganizationMembership.ROLE_OWNER
            and actor_role != OrganizationMembership.ROLE_OWNER
        ):
            raise PermissionDenied(
                "Only organization owners can manage owner invitations."
            )

        instance.status = OrganizationInvitation.STATUS_CANCELLED
        instance.save(update_fields=["status", "updated_at"])

        OrganizationAuditLog.objects.create(
            organization_id=instance.organization_id,
            organization_name=instance.organization.name,
            actor=self.request.user,
            action=OrganizationAuditLog.ACTION_INVITATION_CANCELLED,
            changes={
                "invitation_id": instance.id,
                "email": instance.email,
                "role": instance.role,
            },
        )
        record_admin_event(
            operation="organization.invitation_cancelled",
            action="deleted",
            target_type="organizations.organizationinvitation",
            target_id=instance.id,
            request=self.request,
            payload={
                "organization_id": instance.organization_id,
                "email": instance.email,
            },
            summary=f"Cancelled invitation #{instance.id} for {instance.email}",
        )
        instance.delete()


class OrganizationInvitationVerifyView(APIView):
    """
    Public endpoint to verify signed invitation token before acceptance.
    """

    permission_classes = [AllowAny]

    def get(self, request):
        token = request.query_params.get("token")
        if not token:
            raise ValidationError({"token": "Token query parameter is required."})

        invitation = OrganizationInvitation.verify_and_get_invitation(token)
        return Response(
            {
                "invitation_id": invitation.id,
                "organization_id": invitation.organization_id,
                "organization_name": invitation.organization.name,
                "email": invitation.email,
                "role": invitation.role,
                "invited_by_username": (
                    invitation.invited_by.username if invitation.invited_by else None
                ),
                "expires_at": invitation.expires_at,
                "status": invitation.status,
            },
            status=status.HTTP_200_OK,
        )


class OrganizationInvitationAcceptView(APIView):
    """
    Accepts a signed, single-use invitation. Requires authentication.
    Atomically creates OrganizationMembership and updates invitation status.
    """

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = OrganizationInvitationTokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        token = serializer.validated_data["token"]

        invitation = OrganizationInvitation.verify_and_get_invitation(token)

        # Enforce email identity: signed-in user must match invited email address
        if (
            request.user.email
            and request.user.email.lower() != invitation.email.lower()
        ):
            raise PermissionDenied(
                f"This invitation was sent to {invitation.email}. "
                f"You are currently signed in as {request.user.email}."
            )

        if OrganizationMembership.objects.filter(
            organization=invitation.organization, user=request.user
        ).exists():
            raise ValidationError(
                {"detail": "You are already a member of this organization."}
            )

        with transaction.atomic():
            membership = OrganizationMembership.objects.create(
                organization=invitation.organization,
                user=request.user,
                role=invitation.role,
            )
            invitation.status = OrganizationInvitation.STATUS_ACCEPTED
            invitation.accepted_at = timezone.now()
            invitation.accepted_by = request.user
            invitation.save(
                update_fields=["status", "accepted_at", "accepted_by", "updated_at"]
            )

            # Invalidate cached organization role for permissions
            cache.delete(
                f"user_org_role:{request.user.id}:{invitation.organization_id}"
            )

            OrganizationAuditLog.objects.create(
                organization_id=invitation.organization_id,
                organization_name=invitation.organization.name,
                actor=request.user,
                action=OrganizationAuditLog.ACTION_INVITATION_ACCEPTED,
                changes={
                    "invitation_id": invitation.id,
                    "email": invitation.email,
                    "role": invitation.role,
                    "user_id": request.user.id,
                },
            )
            OrganizationAuditLog.objects.create(
                organization_id=invitation.organization_id,
                organization_name=invitation.organization.name,
                actor=request.user,
                action=OrganizationAuditLog.ACTION_MEMBER_ADDED,
                changes={
                    "user": request.user.id,
                    "role": invitation.role,
                    "via_invitation": invitation.id,
                },
            )
            record_admin_event(
                operation="organization.invitation_accepted",
                action="updated",
                target_type="organizations.organizationinvitation",
                target_id=invitation.id,
                request=request,
                payload={
                    "organization_id": invitation.organization_id,
                    "user_id": request.user.id,
                    "role": invitation.role,
                },
                summary=f"User {request.user.username} accepted invitation to {invitation.organization.name}",
            )

        return Response(
            {
                "detail": "Invitation accepted successfully.",
                "organization_id": invitation.organization_id,
                "organization_name": invitation.organization.name,
                "role": invitation.role,
                "membership_id": membership.id,
            },
            status=status.HTTP_200_OK,
        )


class OrganizationInvitationDeclineView(APIView):
    """
    Declines an invitation using the signed token.
    """

    permission_classes = [AllowAny]

    def post(self, request):
        serializer = OrganizationInvitationTokenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        token = serializer.validated_data["token"]

        invitation = OrganizationInvitation.verify_and_get_invitation(token)

        invitation.status = OrganizationInvitation.STATUS_DECLINED
        invitation.save(update_fields=["status", "updated_at"])

        actor = request.user if request.user and request.user.is_authenticated else None

        OrganizationAuditLog.objects.create(
            organization_id=invitation.organization_id,
            organization_name=invitation.organization.name,
            actor=actor,
            action=OrganizationAuditLog.ACTION_INVITATION_DECLINED,
            changes={
                "invitation_id": invitation.id,
                "email": invitation.email,
            },
        )
        record_admin_event(
            operation="organization.invitation_declined",
            action="updated",
            target_type="organizations.organizationinvitation",
            target_id=invitation.id,
            request=request if actor else None,
            payload={
                "organization_id": invitation.organization_id,
                "invitation_id": invitation.id,
            },
            summary=f"Invitation #{invitation.id} to {invitation.organization.name} was declined",
        )

        return Response({"detail": "Invitation declined."}, status=status.HTTP_200_OK)
