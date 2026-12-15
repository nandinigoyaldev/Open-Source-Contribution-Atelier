"""Tests for the organisation admin fixtures in backend/conftest.py."""

import pytest

from apps.organizations.models import OrganizationMembership

pytestmark = pytest.mark.django_db


def test_org_admin_user_is_admin_of_org_a(org_admin_user, org_a):
    membership = OrganizationMembership.objects.get(
        organization=org_a, user=org_admin_user
    )
    assert membership.role == OrganizationMembership.ROLE_ADMIN
    assert membership.is_admin_or_owner is True


def test_org_admin_user_profile_points_at_org(org_admin_user, org_a):
    assert org_admin_user.user_profile.organization == org_a


def test_org_admin_client_is_authenticated_as_admin(
    org_admin_client, org_admin_user
):
    assert org_admin_client.handler._force_auth_user == org_admin_user


def test_org_admin_client_does_not_clobber_member_client(
    org_admin_client, authed_client_a, user_a, org_admin_user
):
    assert authed_client_a.handler._force_auth_user == user_a
    assert org_admin_client.handler._force_auth_user == org_admin_user
    assert user_a != org_admin_user
