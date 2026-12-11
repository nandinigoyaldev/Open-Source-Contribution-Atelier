"""
Tests for the feed events recorded when a member earns a badge or hits a
streak milestone.
"""

from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone

from apps.progress.models import Badge, StreakProfile, UserBadge
from apps.progress.streak_engine import StreakEngine
from apps.study_groups.models import GroupActivity
from apps.study_groups.tests.factories import (
    GroupMembershipFactory,
    StudyGroupFactory,
)


class GroupFeedEventTestCase(TestCase):
    def setUp(self):
        self.member = User.objects.create_user(username="member", password="pw12345!")
        self.outsider = User.objects.create_user(
            username="outsider", password="pw12345!"
        )
        self.group = self._group("Group One", "group-one")
        self.second_group = self._group("Group Two", "group-two")
        self.other_group = self._group("Other Group", "other-group", self.outsider)

    def _group(self, name, slug, owner=None):
        owner = owner or self.member
        group = StudyGroupFactory(name=name, slug=slug, owner=owner)
        GroupMembershipFactory(user=owner, group=group, owner=True)
        return group

    def _events(self, activity_type, **filters):
        return GroupActivity.objects.filter(activity_type=activity_type, **filters)


class BadgeFeedEventTest(GroupFeedEventTestCase):
    def setUp(self):
        super().setUp()
        self.badge = Badge.objects.create(
            name="First PR", slug="first-pr", description="Merged a first PR"
        )

    def test_new_badge_is_posted_to_each_group_of_the_member(self):
        UserBadge.objects.create(user=self.member, badge=self.badge)

        events = self._events("milestone")
        self.assertEqual(
            sorted(events.values_list("group_id", flat=True)),
            sorted([self.group.id, self.second_group.id]),
        )
        event = events.get(group=self.group)
        self.assertEqual(event.user, self.member)
        self.assertEqual(event.title, "member earned the First PR badge!")
        self.assertEqual(event.metadata["kind"], "badge")
        self.assertEqual(event.metadata["badge_slug"], "first-pr")

    def test_badge_is_not_posted_to_groups_of_other_users(self):
        UserBadge.objects.create(user=self.member, badge=self.badge)

        self.assertFalse(self._events("milestone", group=self.other_group).exists())

    def test_awarding_the_same_badge_again_posts_nothing_new(self):
        UserBadge.objects.get_or_create(user=self.member, badge=self.badge)
        user_badge, created = UserBadge.objects.get_or_create(
            user=self.member, badge=self.badge
        )
        user_badge.save()

        self.assertFalse(created)
        self.assertEqual(self._events("milestone", group=self.group).count(), 1)

    def test_badge_is_not_posted_for_pending_or_banned_membership(self):
        membership = GroupMembershipFactory(
            user=self.member, group=self.other_group, pending=True
        )
        UserBadge.objects.create(user=self.member, badge=self.badge)
        membership.status = "banned"
        membership.save(update_fields=["status"])
        second_badge = Badge.objects.create(
            name="Reviewer", slug="reviewer", description="Reviewed a PR"
        )
        UserBadge.objects.create(user=self.member, badge=second_badge)

        self.assertFalse(self._events("milestone", group=self.other_group).exists())

    def test_user_without_groups_still_gets_the_badge(self):
        loner = User.objects.create_user(username="loner", password="pw12345!")

        UserBadge.objects.create(user=loner, badge=self.badge)

        self.assertTrue(UserBadge.objects.filter(user=loner).exists())
        self.assertFalse(GroupActivity.objects.filter(user=loner).exists())


class StreakFeedEventTest(GroupFeedEventTestCase):
    def _log_days(self, user, days):
        today = timezone.localdate()
        for offset in range(days - 1, -1, -1):
            StreakEngine.record_activity(user, today - timedelta(days=offset))

    def test_streak_milestone_is_posted_to_each_group_of_the_member(self):
        self._log_days(self.member, 3)

        events = self._events("streak")
        self.assertEqual(
            sorted(events.values_list("group_id", flat=True)),
            sorted([self.group.id, self.second_group.id]),
        )
        event = events.get(group=self.group)
        self.assertEqual(event.title, "member reached a 3-day streak!")
        self.assertEqual(event.metadata, {"kind": "streak", "streak_days": 3})
        self.assertFalse(self._events("streak", group=self.other_group).exists())

    def test_days_between_milestones_post_nothing(self):
        self._log_days(self.member, 2)

        self.assertFalse(self._events("streak").exists())

    def test_saving_the_profile_again_does_not_repeat_the_milestone(self):
        self._log_days(self.member, 3)
        profile = StreakProfile.objects.get(user=self.member)

        profile.save()
        StreakEngine.record_activity(self.member, timezone.localdate())

        self.assertEqual(self._events("streak", group=self.group).count(), 1)

    def test_each_milestone_gets_its_own_event(self):
        self._log_days(self.member, 7)

        days = self._events("streak", group=self.group).values_list(
            "metadata__streak_days", flat=True
        )
        self.assertEqual(sorted(days), [3, 7])

    def test_a_later_streak_of_the_same_length_is_posted_again(self):
        self._log_days(self.member, 3)
        GroupActivity.objects.filter(activity_type="streak").update(
            created_at=timezone.now() - timedelta(days=10)
        )
        profile = StreakProfile.objects.get(user=self.member)

        profile.save()

        self.assertEqual(self._events("streak", group=self.group).count(), 2)
