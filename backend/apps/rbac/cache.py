"""
Cached RBAC lookups with version based invalidation.

Effective permission slugs (per user and organization scope) and role names
(per user) are cached under tenant aware keys built by
``CacheManager.get_tenant_cache_key``. Every key embeds a per user version
token. Any change that can alter what a user is allowed to do rotates that
token, so older entries are simply never read again.

Safety rules:
* Any cache error (read, write or version lookup) falls back to the database.
  A failure can only cost speed, never grant access.
* Entries are written under the version that was read *before* the database
  query, so a revoke that races a fill can never be overwritten by stale data.
* Invalidation rotates the version immediately and again after the surrounding
  transaction commits.
* Empty (negative) results use a shorter TTL.
"""

import logging
import time
import uuid

from django.conf import settings
from django.core.cache import cache
from django.db import models, transaction
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_delete
from django.dispatch import receiver

logger = logging.getLogger(__name__)

GLOBAL_SCOPE = "global"
PERMISSIONS_PREFIX = "rbac_permissions"
ROLES_PREFIX = "rbac_roles"
VERSION_TTL = 24 * 60 * 60

_manager = None


def _get_manager():
    global _manager
    if _manager is None:
        from apps.cache.services.cache_manager import CacheManager

        _manager = CacheManager()
    return _manager


def _enabled():
    return getattr(settings, "RBAC_CACHE_ENABLED", True)


def _ttl():
    return int(getattr(settings, "RBAC_CACHE_TTL", 60))


def _negative_ttl():
    return min(int(getattr(settings, "RBAC_CACHE_NEGATIVE_TTL", 15)), _ttl())


def _version_key(user_id):
    return f"rbac:version:{user_id}"


def get_user_version(user_id):
    """Return the current version token for a user, creating one if missing."""
    key = _version_key(user_id)
    token = cache.get(key)
    if token is None:
        token = uuid.uuid4().hex
        cache.add(key, token, VERSION_TTL)
        token = cache.get(key) or token
    return token


# If the version cannot be rotated (cache outage), entries written earlier may
# still be readable once the cache recovers. Until they have expired, skip the
# cache for that user in this process. Other processes are bounded by the TTL.
_bypass_until = {}


def _bump_now(user_ids):
    for user_id in user_ids:
        try:
            cache.set(_version_key(user_id), uuid.uuid4().hex, VERSION_TTL)
        except Exception:
            _bypass_until[user_id] = time.monotonic() + _ttl() + 1
            logger.exception("RBAC cache invalidation failed for user %s", user_id)


def _bypassed(user_id):
    deadline = _bypass_until.get(user_id)
    if deadline is None:
        return False
    if time.monotonic() >= deadline:
        _bypass_until.pop(user_id, None)
        return False
    return True


def invalidate_users(user_ids):
    """
    Drop every cached RBAC entry of the given users.

    Rotates the version now (so the same request sees the change) and once more
    when the current transaction commits (so a concurrent fill that read
    uncommitted-era data is discarded).
    """
    user_ids = {uid for uid in user_ids if uid is not None}
    if not user_ids:
        return
    _bump_now(user_ids)
    try:
        transaction.on_commit(lambda: _bump_now(user_ids))
    except Exception:
        logger.exception("Could not schedule RBAC cache invalidation on commit")


def _scope_for(organization_id):
    return GLOBAL_SCOPE if organization_id is None else organization_id


def _cached_lookup(user_id, organization_id, prefix, loader):
    if not _enabled() or _bypassed(user_id):
        return loader()
    try:
        version = get_user_version(user_id)
        key = _get_manager().get_tenant_cache_key(
            _scope_for(organization_id), prefix, user_id=user_id, version=version
        )
        hit = cache.get(key)
        if hit is not None:
            return frozenset(hit)
    except Exception:
        logger.warning("RBAC cache read failed, using database", exc_info=True)
        return loader()

    result = frozenset(loader())
    try:
        cache.set(key, sorted(result), _ttl() if result else _negative_ttl())
    except Exception:
        logger.warning("RBAC cache write failed", exc_info=True)
    return result


def get_user_permission_slugs(user, organization=None):
    """
    Permission slugs granted to ``user`` through roles.

    With an organization, roles scoped to it plus global roles count. Without
    one, every role of the user counts.
    """
    from apps.rbac.models import UserRole

    organization_id = getattr(organization, "pk", None)

    def load():
        qs = UserRole.objects.filter(user_id=user.pk)
        if organization_id is not None:
            qs = qs.filter(
                models.Q(organization_id=organization_id)
                | models.Q(organization__isnull=True)
            )
        return set(
            qs.filter(role__permissions__slug__isnull=False)
            .values_list("role__permissions__slug", flat=True)
            .distinct()
        )

    if user.pk is None:
        return frozenset(load())
    return _cached_lookup(user.pk, organization_id, PERMISSIONS_PREFIX, load)


def get_user_role_names(user):
    """Names of every role assigned to ``user`` (any organization)."""
    from apps.rbac.models import UserRole

    def load():
        return set(
            UserRole.objects.filter(user_id=user.pk).values_list(
                "role__name", flat=True
            )
        )

    if user.pk is None:
        return frozenset(load())
    return _cached_lookup(user.pk, None, ROLES_PREFIX, load)


# -- Invalidation hooks -------------------------------------------------------


def _users_with_roles(role_ids):
    from apps.rbac.models import UserRole

    return set(
        UserRole.objects.filter(role_id__in=list(role_ids)).values_list(
            "user_id", flat=True
        )
    )


def _users_with_permissions(permission_ids):
    from apps.rbac.models import UserRole

    return set(
        UserRole.objects.filter(role__permissions__in=list(permission_ids))
        .values_list("user_id", flat=True)
        .distinct()
    )


class UserRoleQuerySet(models.QuerySet):
    """Bulk writes skip model signals, so invalidate explicitly here."""

    def bulk_create(self, objs, *args, **kwargs):
        objs = list(objs)
        result = super().bulk_create(objs, *args, **kwargs)
        invalidate_users(o.user_id for o in objs)
        return result

    def bulk_update(self, objs, *args, **kwargs):
        objs = list(objs)
        before = set(
            self.filter(pk__in=[o.pk for o in objs]).values_list("user_id", flat=True)
        )
        result = super().bulk_update(objs, *args, **kwargs)
        invalidate_users(before | {o.user_id for o in objs})
        return result

    def update(self, **kwargs):
        from apps.rbac.models import UserRole

        pks = list(self.values_list("pk", flat=True))
        before = set(self.values_list("user_id", flat=True))
        result = super().update(**kwargs)
        after = set(
            UserRole.objects.filter(pk__in=pks).values_list("user_id", flat=True)
        )
        invalidate_users(before | after)
        return result


@receiver(post_save, dispatch_uid="rbac_cache_userrole_save", sender="rbac.UserRole")
@receiver(
    post_delete, dispatch_uid="rbac_cache_userrole_delete", sender="rbac.UserRole"
)
def _user_role_changed(sender, instance, **kwargs):
    invalidate_users([instance.user_id])


@receiver(post_save, dispatch_uid="rbac_cache_role_save", sender="rbac.Role")
def _role_saved(sender, instance, created, **kwargs):
    if not created:
        invalidate_users(_users_with_roles([instance.pk]))


@receiver(pre_delete, dispatch_uid="rbac_cache_role_pre_delete", sender="rbac.Role")
def _role_pre_delete(sender, instance, **kwargs):
    instance._rbac_cache_users = _users_with_roles([instance.pk])
    invalidate_users(instance._rbac_cache_users)


@receiver(post_delete, dispatch_uid="rbac_cache_role_delete", sender="rbac.Role")
def _role_deleted(sender, instance, **kwargs):
    invalidate_users(getattr(instance, "_rbac_cache_users", ()))


@receiver(post_save, dispatch_uid="rbac_cache_perm_save", sender="rbac.Permission")
def _permission_saved(sender, instance, created, **kwargs):
    if not created:
        invalidate_users(_users_with_permissions([instance.pk]))


@receiver(
    pre_delete, dispatch_uid="rbac_cache_perm_pre_delete", sender="rbac.Permission"
)
def _permission_pre_delete(sender, instance, **kwargs):
    instance._rbac_cache_users = _users_with_permissions([instance.pk])
    invalidate_users(instance._rbac_cache_users)


@receiver(post_delete, dispatch_uid="rbac_cache_perm_delete", sender="rbac.Permission")
def _permission_deleted(sender, instance, **kwargs):
    invalidate_users(getattr(instance, "_rbac_cache_users", ()))


def _role_permissions_m2m(sender, instance, action, reverse, pk_set, **kwargs):
    if action == "pre_clear":
        if reverse:
            instance._rbac_cache_users = _users_with_permissions([instance.pk])
        else:
            instance._rbac_cache_users = _users_with_roles([instance.pk])
        invalidate_users(instance._rbac_cache_users)
    elif action in ("post_add", "post_remove"):
        if reverse:
            users = _users_with_roles(pk_set or [])
        else:
            users = _users_with_roles([instance.pk])
        invalidate_users(users)
    elif action == "post_clear":
        invalidate_users(getattr(instance, "_rbac_cache_users", ()))


def connect_role_permissions():
    from apps.rbac.models import Role

    m2m_changed.connect(
        _role_permissions_m2m,
        sender=getattr(Role.permissions, "through"),
        dispatch_uid="rbac_cache_role_permissions",
    )


@receiver(
    post_save,
    dispatch_uid="rbac_cache_membership_save",
    sender="organizations.OrganizationMembership",
)
@receiver(
    post_delete,
    dispatch_uid="rbac_cache_membership_delete",
    sender="organizations.OrganizationMembership",
)
def _membership_changed(sender, instance, **kwargs):
    invalidate_users([instance.user_id])
