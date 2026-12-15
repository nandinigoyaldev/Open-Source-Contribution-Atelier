# pyright: reportAttributeAccessIssue=false
"""
Tests for the study group factories.
"""

from django.test import TestCase

from apps.study_groups.models import GroupInvite, GroupMembership, StudyGroup
from apps.study_groups.tests.factories import (
    DEFAULT_PASSWORD,
    GroupInviteFactory,
    GroupMembershipFactory,
    StudyGroupFactory,
    UserFactory,
)


class UserFactoryTest(TestCase):
    def test_creates_a_valid_user_with_the_default_password(self):
        user = UserFactory()

        user.full_clean()
        self.assertTrue(user.check_password(DEFAULT_PASSWORD))

    def test_usernames_do_not_collide(self):
        users = UserFactory.create_batch(3)

        self.assertEqual(len({user.username for user in users}), 3)


class StudyGroupFactoryTest(TestCase):
    def test_creates_a_valid_group_in_one_call(self):
        group = StudyGroupFactory()

        group.full_clean()
        self.assertIsNotNone(group.pk)
        self.assertEqual(group.visibility, StudyGroup.Visibility.PUBLIC)
        self.assertFalse(group.is_full)
        self.assertFalse(group.is_archived)

    def test_groups_get_their_own_owner_name_and_slug(self):
        first, second = StudyGroupFactory.create_batch(2)

        self.assertNotEqual(first.owner, second.owner)
        self.assertNotEqual(first.name, second.name)
        self.assertNotEqual(first.slug, second.slug)

    def test_an_explicit_owner_is_used_and_no_extra_user_is_made(self):
        owner = UserFactory()

        group = StudyGroupFactory(owner=owner)

        self.assertEqual(group.owner, owner)
        self.assertEqual(owner.__class__.objects.count(), 1)

    def test_full_trait_fills_the_group(self):
        group = StudyGroupFactory(full=True)

        self.assertEqual(group.member_count, group.max_members)
        self.assertTrue(group.is_full)

    def test_full_trait_follows_an_explicit_max_members(self):
        group = StudyGroupFactory(full=True, max_members=10)

        self.assertEqual(group.member_count, 10)
        self.assertTrue(group.is_full)

    def test_archived_trait(self):
        self.assertTrue(StudyGroupFactory(archived=True).is_archived)

    def test_visibility_traits(self):
        self.assertEqual(
            StudyGroupFactory(private=True).visibility,
            StudyGroup.Visibility.PRIVATE,
        )
        self.assertEqual(
            StudyGroupFactory(invite_only=True).visibility,
            StudyGroup.Visibility.INVITE_ONLY,
        )

    def test_no_membership_is_created_by_default(self):
        group = StudyGroupFactory()

        self.assertEqual(GroupMembership.objects.filter(group=group).count(), 0)

    def test_with_owner_membership_adds_the_owner_as_an_active_owner(self):
        group = StudyGroupFactory(with_owner_membership=True)

        membership = GroupMembership.objects.get(group=group)
        self.assertEqual(membership.user, group.owner)
        self.assertEqual(membership.role, GroupMembership.Role.OWNER)
        self.assertEqual(membership.status, GroupMembership.Status.ACTIVE)


class GroupMembershipFactoryTest(TestCase):
    def test_creates_a_valid_active_member_in_one_call(self):
        membership = GroupMembershipFactory()

        membership.full_clean()
        self.assertEqual(membership.role, GroupMembership.Role.MEMBER)
        self.assertEqual(membership.status, GroupMembership.Status.ACTIVE)
        self.assertTrue(membership.group.is_member(membership.user))

    def test_an_explicit_group_is_used_and_no_extra_group_is_made(self):
        group = StudyGroupFactory()

        GroupMembershipFactory.create_batch(3, group=group)

        self.assertEqual(StudyGroup.objects.count(), 1)
        self.assertEqual(GroupMembership.objects.filter(group=group).count(), 3)

    def test_status_traits(self):
        self.assertEqual(
            GroupMembershipFactory(pending=True).status,
            GroupMembership.Status.PENDING,
        )
        self.assertEqual(
            GroupMembershipFactory(banned=True).status,
            GroupMembership.Status.BANNED,
        )

    def test_role_traits(self):
        self.assertEqual(
            GroupMembershipFactory(owner=True).role, GroupMembership.Role.OWNER
        )
        admin = GroupMembershipFactory(admin=True)
        self.assertEqual(admin.role, GroupMembership.Role.ADMIN)
        self.assertTrue(admin.is_officer)
        self.assertEqual(
            GroupMembershipFactory(moderator=True).role,
            GroupMembership.Role.MODERATOR,
        )

    def test_traits_combine(self):
        membership = GroupMembershipFactory(admin=True, pending=True)

        self.assertEqual(membership.role, GroupMembership.Role.ADMIN)
        self.assertEqual(membership.status, GroupMembership.Status.PENDING)


class GroupInviteFactoryTest(TestCase):
    def test_creates_a_valid_pending_invite_in_one_call(self):
        invite = GroupInviteFactory()

        invite.full_clean()
        self.assertEqual(invite.status, GroupInvite.Status.PENDING)
        self.assertFalse(invite.is_expired)
        self.assertTrue(invite.email)

    def test_tokens_do_not_collide(self):
        invites = GroupInviteFactory.create_batch(3)

        self.assertEqual(len({invite.token for invite in invites}), 3)

    def test_an_invite_can_target_an_existing_user_instead_of_an_email(self):
        invitee = UserFactory()

        invite = GroupInviteFactory(invited_user=invitee, email="")

        self.assertEqual(invite.invited_user, invitee)
        self.assertEqual(invite.email, "")

    def test_status_traits(self):
        self.assertEqual(
            GroupInviteFactory(pending=True).status, GroupInvite.Status.PENDING
        )
        self.assertEqual(
            GroupInviteFactory(accepted=True).status, GroupInvite.Status.ACCEPTED
        )
        self.assertEqual(
            GroupInviteFactory(declined=True).status, GroupInvite.Status.DECLINED
        )

    def test_expired_trait_puts_the_expiry_in_the_past(self):
        invite = GroupInviteFactory(expired=True)

        self.assertTrue(invite.is_expired)
        self.assertEqual(invite.status, GroupInvite.Status.PENDING)
