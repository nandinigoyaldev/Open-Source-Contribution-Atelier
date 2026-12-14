from __future__ import annotations

from typing import Any, Optional

from rest_framework.permissions import BasePermission


def get_user_profile_organization_id(user) -> Optional[int]:
    """Return the user's profile organization ID if configured, else None."""
    if not user or not getattr(user, "is_authenticated", False):
        return None
    try:
        profile = user.user_profile
    except Exception:
        profile = None
    return getattr(profile, "organization_id", None) if profile is not None else None


def get_invoice_organization_id(invoice) -> Optional[int]:
    """Return the organization ID explicitly linked to an invoice, if any."""
    if getattr(invoice, "organization_id", None) is not None:
        return invoice.organization_id
    return None


def get_user_member_organization_ids(user) -> set[int]:
    """Return all organization IDs the user belongs to via profile or membership."""
    if not user or not getattr(user, "is_authenticated", False):
        return set()

    from apps.organizations.models import OrganizationMembership

    memberships: Any = OrganizationMembership._default_manager
    org_ids = set(
        memberships.filter(user_id=user.id).values_list("organization_id", flat=True)
    )
    profile_org_id = get_user_profile_organization_id(user)
    if profile_org_id is not None:
        org_ids.add(profile_org_id)
    return org_ids


def get_admin_organization_ids(user) -> set[int]:
    """
    Return organization IDs where the user is an authorized admin or owner.

    Covers:
    - OrganizationMembership roles 'owner' and 'admin'
    - RBAC UserRole 'Admin' scoped to an organization
    - Tenant-scoped Django staff users (is_staff=True with an organization)
    """
    if not user or not getattr(user, "is_authenticated", False):
        return set()

    from apps.organizations.models import OrganizationMembership
    from apps.rbac.models import UserRole

    memberships: Any = OrganizationMembership._default_manager
    user_roles: Any = UserRole._default_manager
    org_ids = set(
        memberships.filter(
            user_id=user.id,
            role__in=(
                OrganizationMembership.ROLE_OWNER,
                OrganizationMembership.ROLE_ADMIN,
            ),
        ).values_list("organization_id", flat=True)
    )
    org_ids.update(
        user_roles.filter(
            user_id=user.id,
            role__name="Admin",
            organization__isnull=False,
        ).values_list("organization_id", flat=True)
    )
    if getattr(user, "is_staff", False):
        org_ids.update(get_user_member_organization_ids(user))
    return org_ids


GLOBAL_BILLING_PERMISSION_SLUGS = ("billing.admin", "billing.view_all_invoices")


def is_global_billing_admin(user) -> bool:
    """
    True only for platform superusers or users with an explicit platform-wide
    (organization=None) RBAC Admin role or global billing permission grant.

    Django `is_staff` alone (including staff with zero organization memberships)
    does NOT grant global cross-tenant billing access; staff users are scoped
    to their own organizations via `get_admin_organization_ids`.
    """
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if getattr(user, "is_superuser", False):
        return True

    from django.db.models import Q

    from apps.rbac.models import UserRole

    user_roles: Any = UserRole._default_manager
    return user_roles.filter(
        Q(role__name="Admin")
        | Q(role__permissions__slug__in=GLOBAL_BILLING_PERMISSION_SLUGS),
        user_id=user.id,
        organization__isnull=True,
    ).exists()


def can_user_access_invoice(user, invoice) -> bool:
    """
    Authorize invoice access for:
    - Platform/global billing admins
    - The invoice owner (unless the invoice belongs to an organization they no
      longer belong to without an independent admin grant for that organization)
    - An owner or admin of the invoice's organization
    """
    if not user or not getattr(user, "is_authenticated", False):
        return False
    if is_global_billing_admin(user):
        return True

    invoice_org_id = get_invoice_organization_id(invoice)

    if invoice.user_id == user.id:
        if invoice_org_id is None:
            return True
        user_org_ids = get_user_member_organization_ids(user)
        if not user_org_ids or invoice_org_id in user_org_ids:
            return True

    if invoice_org_id is not None and invoice_org_id in get_admin_organization_ids(
        user
    ):
        return True

    return False


class IsInvoiceOwnerOrAuthorisedAdmin(BasePermission):
    """Allow access only to the invoice owner or an authorised admin."""

    message = "You do not have permission to access this invoice."

    def has_permission(self, request, view):  # type: ignore[override]
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj):  # type: ignore[override]
        return can_user_access_invoice(request.user, obj)
