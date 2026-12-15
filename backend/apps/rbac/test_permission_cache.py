# pyright: reportAttributeAccessIssue=false, reportOptionalContextManager=false

"""Tests for the cached RBAC permission lookups and their invalidation."""

from unittest.mock import PropertyMock, patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIRequestFactory

from apps.core.permissions import (
    HasAnyPermission,
    HasAnyRole,
    HasPermission,
    HasRole,
)
from apps.organizations.models import Organization, OrganizationMembership
from apps.rbac import cache as rbac_cache
from apps.rbac.models import Permission, Role, UserRole

User = get_user_model()


class RbacCacheBase(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(username="u1", password="x")
        self.other = User.objects.create_user(username="u2", password="x")
        self.org_a = Organization.objects.create(name="Org A", slug="org-a")
        self.org_b = Organization.objects.create(name="Org B", slug="org-b")
        self.perm = Permission.objects.create(slug="edit_content")
        self.perm2 = Permission.objects.create(slug="view_reports")
        self.role = Role.objects.create(name="Editor")
        self.role.permissions.add(self.perm)

    def tearDown(self):
        cache.clear()
        rbac_cache._bypass_until.clear()

    def request_for(self, user):
        request = APIRequestFactory().get("/")
        request.user = user
        return request

    def check(self, user, slug="edit_content", organization=None):
        request = self.request_for(user)
        with patch.object(
            User, "organization", new_callable=PropertyMock, return_value=organization
        ):
            return HasPermission(slug).has_permission(request, None)


class CacheHitMissTests(RbacCacheBase):
    def test_second_check_is_served_from_cache(self):
        UserRole.objects.create(user=self.user, role=self.role)
        with self.assertNumQueries(1):
            self.assertTrue(self.check(self.user))
        with self.assertNumQueries(0):
            self.assertTrue(self.check(self.user))

    def test_roles_are_cached(self):
        UserRole.objects.create(user=self.user, role=self.role)
        request = self.request_for(self.user)
        with self.assertNumQueries(1):
            self.assertTrue(HasRole("Editor").has_permission(request, None))
        with self.assertNumQueries(0):
            self.assertTrue(HasAnyRole(["Editor", "X"]).has_permission(request, None))
            self.assertFalse(HasRole("Admin").has_permission(request, None))

    def test_has_any_permission(self):
        UserRole.objects.create(user=self.user, role=self.role)
        request = self.request_for(self.user)
        self.assertTrue(
            HasAnyPermission(["nope", "edit_content"]).has_permission(request, None)
        )
        self.assertFalse(HasAnyPermission(["nope"]).has_permission(request, None))

    def test_denied_result_is_cached_with_short_ttl(self):
        with patch.object(rbac_cache.cache, "set", wraps=cache.set) as spy:
            self.assertFalse(self.check(self.user))
        ttls = [c.args[2] for c in spy.call_args_list if len(c.args) > 2]
        self.assertIn(rbac_cache._negative_ttl(), ttls)


class InvalidationTests(RbacCacheBase):
    def test_revoke_is_immediate(self):
        ur = UserRole.objects.create(user=self.user, role=self.role)
        self.assertTrue(self.check(self.user))
        ur.delete()
        self.assertFalse(self.check(self.user))

    def test_grant_after_cached_denial(self):
        self.assertFalse(self.check(self.user))
        UserRole.objects.create(user=self.user, role=self.role)
        self.assertTrue(self.check(self.user))

    def test_queryset_delete_revokes(self):
        UserRole.objects.create(user=self.user, role=self.role)
        self.assertTrue(self.check(self.user))
        UserRole.objects.filter(user=self.user).delete()
        self.assertFalse(self.check(self.user))

    def test_role_permission_removed(self):
        UserRole.objects.create(user=self.user, role=self.role)
        self.assertTrue(self.check(self.user))
        self.role.permissions.remove(self.perm)
        self.assertFalse(self.check(self.user))

    def test_role_permission_added_and_set_and_clear(self):
        UserRole.objects.create(user=self.user, role=self.role)
        self.assertFalse(self.check(self.user, "view_reports"))
        self.role.permissions.add(self.perm2)
        self.assertTrue(self.check(self.user, "view_reports"))
        self.role.permissions.set([self.perm])
        self.assertFalse(self.check(self.user, "view_reports"))
        self.role.permissions.clear()
        self.assertFalse(self.check(self.user))

    def test_reverse_permission_side_changes(self):
        UserRole.objects.create(user=self.user, role=self.role)
        self.assertTrue(self.check(self.user))
        self.perm.roles.clear()
        self.assertFalse(self.check(self.user))

    def test_role_deleted_and_renamed(self):
        UserRole.objects.create(user=self.user, role=self.role)
        self.assertTrue(
            HasRole("Editor").has_permission(self.request_for(self.user), None)
        )
        self.role.name = "Writer"
        self.role.save()
        request = self.request_for(self.user)
        self.assertFalse(HasRole("Editor").has_permission(request, None))
        self.assertTrue(HasRole("Writer").has_permission(request, None))
        self.role.delete()
        self.assertFalse(HasRole("Writer").has_permission(request, None))
        self.assertFalse(self.check(self.user))

    def test_permission_deleted_and_slug_renamed(self):
        UserRole.objects.create(user=self.user, role=self.role)
        self.assertTrue(self.check(self.user))
        self.perm.slug = "renamed"
        self.perm.save()
        self.assertFalse(self.check(self.user))
        self.assertTrue(self.check(self.user, "renamed"))
        self.perm.delete()
        self.assertFalse(self.check(self.user, "renamed"))

    def test_bulk_create_update_and_queryset_update(self):
        self.assertFalse(self.check(self.user))
        UserRole.objects.bulk_create([UserRole(user=self.user, role=self.role)])
        self.assertTrue(self.check(self.user))
        UserRole.objects.filter(user=self.user).update(user=self.other)
        self.assertFalse(self.check(self.user))
        self.assertTrue(self.check(self.other))

    def test_bulk_update(self):
        ur = UserRole.objects.create(user=self.user, role=self.role)
        self.assertTrue(self.check(self.user))
        ur.user = self.other
        UserRole.objects.bulk_update([ur], ["user"])
        self.assertFalse(self.check(self.user))
        self.assertTrue(self.check(self.other))

    def test_user_delete_cascade_and_membership_change(self):
        UserRole.objects.create(user=self.user, role=self.role)
        self.check(self.user)
        before = cache.get(rbac_cache._version_key(self.user.pk))
        OrganizationMembership.objects.create(
            organization=self.org_a, user=self.user, role="member"
        )
        self.assertNotEqual(before, cache.get(rbac_cache._version_key(self.user.pk)))

    def test_other_users_cache_untouched(self):
        UserRole.objects.create(user=self.other, role=self.role)
        self.assertTrue(self.check(self.other))
        UserRole.objects.create(user=self.user, role=self.role)
        with self.assertNumQueries(0):
            self.assertTrue(self.check(self.other))

    def test_transaction_on_commit_bumps_again(self):
        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            UserRole.objects.create(user=self.user, role=self.role)
        self.assertTrue(self.check(self.user))
        before = cache.get(rbac_cache._version_key(self.user.pk))
        for cb in callbacks:
            cb()
        self.assertNotEqual(before, cache.get(rbac_cache._version_key(self.user.pk)))


class TenantIsolationTests(RbacCacheBase):
    def test_org_scoped_roles_do_not_leak(self):
        UserRole.objects.create(user=self.user, role=self.role, organization=self.org_a)
        self.assertTrue(self.check(self.user, organization=self.org_a))
        self.assertFalse(self.check(self.user, organization=self.org_b))
        self.assertTrue(self.check(self.user, organization=self.org_a))

    def test_global_role_applies_to_all_orgs(self):
        UserRole.objects.create(user=self.user, role=self.role)
        self.assertTrue(self.check(self.user, organization=self.org_a))
        self.assertTrue(self.check(self.user, organization=self.org_b))

    def test_keys_differ_per_tenant_and_user(self):
        manager = rbac_cache._get_manager()
        keys = {
            manager.get_tenant_cache_key(t, "rbac_permissions", user_id=u, version="v")
            for t in (self.org_a.pk, self.org_b.pk, "global")
            for u in (self.user.pk, self.other.pk)
        }
        self.assertEqual(len(keys), 6)

    def test_revoke_in_one_org_invalidates_all_scopes(self):
        ur = UserRole.objects.create(
            user=self.user, role=self.role, organization=self.org_a
        )
        self.assertTrue(self.check(self.user, organization=self.org_a))
        self.assertTrue(self.check(self.user))
        ur.delete()
        self.assertFalse(self.check(self.user, organization=self.org_a))
        self.assertFalse(self.check(self.user))


class CacheFailureTests(RbacCacheBase):
    def test_backend_errors_fall_back_to_database(self):
        UserRole.objects.create(user=self.user, role=self.role)
        boom = RuntimeError("cache down")
        with (
            patch.object(cache, "get", side_effect=boom),
            patch.object(cache, "set", side_effect=boom),
            patch.object(cache, "add", side_effect=boom),
        ):
            self.assertTrue(self.check(self.user))
            self.assertFalse(self.check(self.user, "view_reports"))

    def test_failure_never_grants_after_revoke(self):
        ur = UserRole.objects.create(user=self.user, role=self.role)
        self.assertTrue(self.check(self.user))
        boom = RuntimeError("cache down")
        with (
            patch.object(cache, "get", side_effect=boom),
            patch.object(cache, "set", side_effect=boom),
        ):
            ur.delete()
            self.assertFalse(self.check(self.user))
        # cache is back: the stale grant must not reappear
        self.assertIn(self.user.pk, rbac_cache._bypass_until)
        self.assertFalse(self.check(self.user))

    def test_write_failure_still_returns_db_answer(self):
        UserRole.objects.create(user=self.user, role=self.role)
        with patch.object(cache, "set", side_effect=RuntimeError("x")):
            self.assertTrue(self.check(self.user))

    def test_disabled_setting_bypasses_cache(self):
        UserRole.objects.create(user=self.user, role=self.role)
        with self.settings(RBAC_CACHE_ENABLED=False):
            self.check(self.user)
            with self.assertNumQueries(1):
                self.assertTrue(self.check(self.user))

    def test_superuser_and_anonymous_unchanged(self):
        admin = User.objects.create_superuser(username="root", password="x")
        self.assertTrue(self.check(admin))
        request = APIRequestFactory().get("/")
        request.user = type("Anon", (), {"is_authenticated": False})()
        self.assertFalse(HasPermission("edit_content").has_permission(request, None))
