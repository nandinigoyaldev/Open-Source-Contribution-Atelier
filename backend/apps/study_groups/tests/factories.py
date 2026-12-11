# pyright: reportPrivateImportUsage=false, reportIncompatibleVariableOverride=false
"""
factory_boy factories for the study group models.

Each factory builds a valid, saved object from a single call and creates the
objects it depends on, so a test only states what it cares about:

    group = StudyGroupFactory()                          # owner, name and slug filled in
    full_group = StudyGroupFactory(full=True)            # member_count == max_members
    pending = GroupMembershipFactory(group=group, pending=True)
    invite = GroupInviteFactory(group=group, expired=True)

Names, slugs, usernames and invite tokens come from sequences, so several
objects of one kind never collide. Pass any field explicitly to override it.
"""

from datetime import timedelta

import factory
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.study_groups.models import GroupInvite, GroupMembership, StudyGroup

DEFAULT_PASSWORD = "pass123"


class UserFactory(factory.django.DjangoModelFactory):
    """A user who can log in with ``DEFAULT_PASSWORD``."""

    class Meta:
        model = get_user_model()
        django_get_or_create = ("username",)

    username = factory.Sequence(lambda n: f"factory_user{n}")
    email = factory.LazyAttribute(lambda user: f"{user.username}@example.com")
    password = factory.django.Password(DEFAULT_PASSWORD)


class StudyGroupFactory(factory.django.DjangoModelFactory):
    """A public study group with an owner.

    The owner is *not* added as a member unless ``with_owner_membership=True``,
    because most tests want to control the membership rows themselves.

    Traits:
        full: ``member_count`` equals ``max_members`` (``is_full`` is true).
        archived: ``is_archived`` is true.
        private / invite_only: sets ``visibility``.
    """

    class Meta:
        model = StudyGroup

    name = factory.Sequence(lambda n: f"Study Group {n}")
    slug = factory.Sequence(lambda n: f"study-group-{n}")
    owner = factory.SubFactory(UserFactory)
    # Declared (the model default) so the ``full`` trait can refer to it.
    max_members = 50

    class Params:
        full = factory.Trait(member_count=factory.SelfAttribute("max_members"))
        archived = factory.Trait(is_archived=True)
        private = factory.Trait(visibility=StudyGroup.Visibility.PRIVATE)
        invite_only = factory.Trait(visibility=StudyGroup.Visibility.INVITE_ONLY)

    @factory.post_generation
    def with_owner_membership(self, create, extracted, **kwargs):
        """``with_owner_membership=True`` also saves the owner's membership row."""
        if create and extracted:
            GroupMembershipFactory(
                group=self,
                user=self.owner,
                role=GroupMembership.Role.OWNER,
            )


class GroupMembershipFactory(factory.django.DjangoModelFactory):
    """An active member of a group.

    Traits:
        pending / banned: sets ``status`` (the default is active).
        owner / admin / moderator: sets ``role`` (the default is member).
    """

    class Meta:
        model = GroupMembership

    user = factory.SubFactory(UserFactory)
    group = factory.SubFactory(StudyGroupFactory)

    class Params:
        pending = factory.Trait(status=GroupMembership.Status.PENDING)
        banned = factory.Trait(status=GroupMembership.Status.BANNED)
        owner = factory.Trait(role=GroupMembership.Role.OWNER)
        admin = factory.Trait(role=GroupMembership.Role.ADMIN)
        moderator = factory.Trait(role=GroupMembership.Role.MODERATOR)


class GroupInviteFactory(factory.django.DjangoModelFactory):
    """A pending invitation that expires in a week.

    The invite is addressed to an email address; pass ``invited_user`` to
    invite an existing user instead.

    Traits:
        pending / accepted / declined: sets ``status`` (the default is pending).
        expired: ``expires_at`` is in the past. The status stays pending, which
            is how an invite nobody answered looks in the database.
    """

    class Meta:
        model = GroupInvite

    group = factory.SubFactory(StudyGroupFactory)
    invited_by = factory.SubFactory(UserFactory)
    email = factory.Sequence(lambda n: f"invitee{n}@example.com")
    token = factory.Sequence(lambda n: f"invite-token-{n}")
    expires_at = factory.LazyFunction(lambda: timezone.now() + timedelta(days=7))

    class Params:
        pending = factory.Trait(status=GroupInvite.Status.PENDING)
        accepted = factory.Trait(status=GroupInvite.Status.ACCEPTED)
        declined = factory.Trait(status=GroupInvite.Status.DECLINED)
        expired = factory.Trait(
            expires_at=factory.LazyFunction(lambda: timezone.now() - timedelta(hours=1))
        )
