from rest_framework.permissions import BasePermission

from apps.core.permissions import (
    IsMembershipOrgAdminOrOwner,
    IsOrganizationAdminOrOwner,
    IsOrganizationMember,
    get_cached_organization_role,
)


class IsInvitationOrgAdminOrOwner(BasePermission):
    """
    Grants access to invitation management only if the requesting user is an
    owner or admin of the organization (identified by organization_pk in URL).
    Unlike general memberships, regular members cannot list or manage invitations.
    """

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False

        organization_id = view.kwargs.get("organization_pk")
        if organization_id is None:
            return False

        role = get_cached_organization_role(request.user.id, organization_id)
        if role is None:
            return False

        from apps.organizations.models import OrganizationMembership

        return role in (
            OrganizationMembership.ROLE_OWNER,
            OrganizationMembership.ROLE_ADMIN,
        )


__all__ = [
    "IsOrganizationMember",
    "IsOrganizationAdminOrOwner",
    "IsMembershipOrgAdminOrOwner",
    "IsInvitationOrgAdminOrOwner",
    "get_cached_organization_role",
]
