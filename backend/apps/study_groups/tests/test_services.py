"""
Tests for Study Groups services.
"""

from django.contrib.auth.models import User
from django.test import TestCase

from apps.study_groups.models import (
    GroupActivity,
    GroupChallenge,
    GroupChallengeParticipant,
    GroupGoal,
    GroupInvite,
    GroupMembership,
    GroupResource,
)
from apps.study_groups.services import (
    accept_invite,
    create_invite,
    discover_groups,
    get_group_stats,
    get_platform_group_stats,
    record_group_activity,
)
from apps.study_groups.tests.factories import (
    GroupInviteFactory,
    GroupMembershipFactory,
    StudyGroupFactory,
)


class RecordGroupActivityTest(TestCase):
    """Tests for record_group_activity service."""

    def setUp(self):
        self.user = User.objects.create_user(username="user1", password="pass123")
        self.group = StudyGroupFactory(name="Test", slug="test", owner=self.user)
        GroupMembershipFactory(user=self.user, group=self.group)

    def test_record_lesson_activity(self):
        a = record_group_activity(
            self.group,
            self.user,
            "lesson",
            "Completed Lesson 1",
        )
        self.assertEqual(a.activity_type, "lesson")
        self.user.study_group_memberships.first().refresh_from_db()
        m = GroupMembership.objects.get(user=self.user, group=self.group)
        self.assertEqual(m.lessons_completed, 1)

    def test_record_xp_activity(self):
        a = record_group_activity(
            self.group,
            self.user,
            "xp",
            "Earned XP",
            xp_value=50,
        )
        self.group.refresh_from_db()
        self.assertEqual(self.group.total_xp, 50)

    def test_record_quiz_activity(self):
        record_group_activity(self.group, self.user, "quiz", "Quiz passed")
        m = GroupMembership.objects.get(user=self.user, group=self.group)
        self.assertEqual(m.quizzes_passed, 1)

    def test_record_join_activity(self):
        a = record_group_activity(
            self.group,
            self.user,
            "join",
            "Joined!",
        )
        self.assertEqual(a.activity_type, "join")

    def test_accumulates_xp(self):
        record_group_activity(self.group, self.user, "xp", "First", xp_value=30)
        record_group_activity(self.group, self.user, "xp", "Second", xp_value=20)
        self.group.refresh_from_db()
        self.assertEqual(self.group.total_xp, 50)


class CreateInviteTest(TestCase):
    """Tests for create_invite service."""

    def setUp(self):
        self.owner = User.objects.create_user(username="owner", password="pass123")
        self.group = StudyGroupFactory(owner=self.owner)

    def test_create_email_invite(self):
        result = create_invite(self.group, self.owner, email="test@example.com")
        self.assertIn("token", result)
        self.assertIn("expires_at", result)

    def test_create_user_invite(self):
        target = User.objects.create_user(username="target", password="pass123")
        result = create_invite(self.group, self.owner, invited_user=target)
        self.assertIn("token", result)

    def test_invite_record_created(self):
        create_invite(self.group, self.owner, email="a@b.com")
        self.assertEqual(GroupInvite.objects.count(), 1)


class AcceptInviteTest(TestCase):
    """Tests for accept_invite service."""

    def setUp(self):
        self.owner = User.objects.create_user(username="owner", password="pass123")
        self.new_user = User.objects.create_user(username="newbie", password="pass123")
        self.group = StudyGroupFactory(owner=self.owner, max_members=10)
        GroupMembershipFactory(user=self.owner, group=self.group, owner=True)

    def test_accept_valid_invite(self):
        invite = GroupInviteFactory(
            group=self.group,
            invited_by=self.owner,
            invited_user=self.new_user,
            token="validtoken",
        )
        result = accept_invite("validtoken", self.new_user)
        self.assertTrue(result.get("success"))
        self.assertTrue(
            GroupMembership.objects.filter(
                group=self.group, user=self.new_user
            ).exists()
        )

    def test_accept_invalid_token(self):
        result = accept_invite("badtoken", self.new_user)
        self.assertIn("error", result)

    def test_accept_expired_invite(self):
        invite = GroupInviteFactory(
            group=self.group,
            invited_by=self.owner,
            invited_user=self.new_user,
            token="expiredtoken",
            expired=True,
        )
        result = accept_invite("expiredtoken", self.new_user)
        self.assertIn("error", result)

    def test_accept_already_accepted(self):
        invite = GroupInviteFactory(
            group=self.group,
            invited_by=self.owner,
            invited_user=self.new_user,
            token="alreadyaccepted",
            accepted=True,
        )
        result = accept_invite("alreadyaccepted", self.new_user)
        self.assertIn("error", result)

    def test_accept_full_group(self):
        self.group.max_members = 1
        self.group.save()
        invite = GroupInviteFactory(
            group=self.group,
            invited_by=self.owner,
            invited_user=self.new_user,
            token="fulltoken",
        )
        result = accept_invite("fulltoken", self.new_user)
        self.assertIn("error", result)


class GetGroupStatsTest(TestCase):
    """Tests for get_group_stats service."""

    def setUp(self):
        self.user = User.objects.create_user(username="user1", password="pass123")
        self.group = StudyGroupFactory(owner=self.user)
        GroupMembershipFactory(user=self.user, group=self.group)

    def test_empty_group_stats(self):
        stats = get_group_stats(self.group)
        self.assertEqual(stats["member_count"], 1)
        self.assertEqual(stats["total_xp"], 0)

    def test_with_activity(self):
        record_group_activity(
            self.group,
            self.user,
            "xp",
            "XP",
            xp_value=100,
        )
        stats = get_group_stats(self.group)
        self.assertEqual(stats["total_xp"], 100)


class DiscoverGroupsTest(TestCase):
    """Tests for discover_groups service."""

    def setUp(self):
        self.user = User.objects.create_user(username="user1", password="pass123")

    def test_discover_public(self):
        StudyGroupFactory(
            name="Public", slug="public", owner=self.user, visibility="public"
        )
        groups = discover_groups(self.user)
        self.assertEqual(len(groups), 1)

    def test_excludes_private(self):
        StudyGroupFactory(
            name="Private", slug="private", owner=self.user, visibility="private"
        )
        groups = discover_groups(self.user)
        self.assertEqual(len(groups), 0)

    def test_excludes_joined(self):
        g = StudyGroupFactory(
            name="Joined", slug="joined", owner=self.user, visibility="public"
        )
        GroupMembershipFactory(user=self.user, group=g)
        groups = discover_groups(self.user)
        self.assertEqual(len(groups), 0)

    def test_category_filter(self):
        StudyGroupFactory(
            name="Python",
            slug="python",
            owner=self.user,
            visibility="public",
            category="python",
        )
        StudyGroupFactory(
            name="JS",
            slug="js",
            owner=self.user,
            visibility="public",
            category="javascript",
        )
        groups = discover_groups(self.user, category="python")
        self.assertEqual(len(groups), 1)

    def test_search(self):
        StudyGroupFactory(
            name="Django Experts",
            slug="django-experts",
            owner=self.user,
            visibility="public",
            description="Learn Django together",
        )
        groups = discover_groups(self.user, search="Django")
        self.assertEqual(len(groups), 1)


class GetPlatformGroupStatsTest(TestCase):
    """Tests for get_platform_group_stats."""

    def setUp(self):
        self.user = User.objects.create_user(username="user1", password="pass123")

    def test_empty_stats(self):
        stats = get_platform_group_stats()
        self.assertEqual(stats["total_groups"], 0)

    def test_with_groups(self):
        StudyGroupFactory(name="G1", slug="g1", owner=self.user)
        StudyGroupFactory(name="G2", slug="g2", owner=self.user)
        stats = get_platform_group_stats()
        self.assertEqual(stats["total_groups"], 2)
        self.assertEqual(stats["total_members"], 2)
