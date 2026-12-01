"""
Feed events for things a member achieves outside the study group app.

A badge or a streak milestone is earned once per user, so the event is copied
into the feed of every group the user is an active member of.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone

from apps.progress.models import STREAK_MILESTONES, StreakProfile, UserBadge

from .models import GroupActivity, GroupMembership
from .services import record_group_activity

logger = logging.getLogger(__name__)

STREAK_MILESTONE_LABELS = {m["days"]: m["label"] for m in STREAK_MILESTONES}


def _active_memberships(user_id):
    return GroupMembership.objects.filter(
        user_id=user_id,
        status=GroupMembership.Status.ACTIVE,
    ).select_related("group")


@receiver(post_save, sender=UserBadge)
def record_badge_in_group_feeds(sender, instance, created, raw=False, **kwargs):
    """Post an achievement event when a member earns a new badge."""
    if raw or not created:
        return

    try:
        with transaction.atomic():
            memberships = list(_active_memberships(instance.user_id))
            if not memberships:
                return
            user = instance.user
            badge = instance.badge
            for membership in memberships:
                record_group_activity(
                    group=membership.group,
                    user=user,
                    activity_type=GroupActivity.ActivityType.MILESTONE,
                    title=f"{user.username} earned the {badge.name} badge!",
                    metadata={
                        "kind": "badge",
                        "badge_id": badge.pk,
                        "badge_slug": badge.slug,
                    },
                )
    except Exception:
        # The feed is a side effect: never fail the badge award because of it.
        logger.exception(
            "Could not record badge %s in the group feeds of user %s",
            instance.badge_id,
            instance.user_id,
        )


@receiver(post_save, sender=StreakProfile)
def record_streak_milestone_in_group_feeds(sender, instance, raw=False, **kwargs):
    """Post a streak event when a member's streak lands on a milestone."""
    days = instance.current_streak
    if raw or days not in STREAK_MILESTONE_LABELS:
        return

    try:
        with transaction.atomic():
            memberships = list(_active_memberships(instance.user_id))
            if not memberships:
                return
            user = instance.user
            # The profile is saved more than once while the streak sits on the
            # same value. A new streak of this length needs at least `days`
            # days, so anything newer than that is the same milestone.
            window_start = timezone.now() - timedelta(days=days - 1)
            already_recorded = set(
                GroupActivity.objects.filter(
                    user_id=instance.user_id,
                    group__in=[m.group for m in memberships],
                    activity_type=GroupActivity.ActivityType.STREAK,
                    metadata__streak_days=days,
                    created_at__gte=window_start,
                ).values_list("group_id", flat=True)
            )
            for membership in memberships:
                if membership.group_id in already_recorded:
                    continue
                record_group_activity(
                    group=membership.group,
                    user=user,
                    activity_type=GroupActivity.ActivityType.STREAK,
                    title=f"{user.username} reached a {days}-day streak!",
                    description=STREAK_MILESTONE_LABELS[days],
                    metadata={"kind": "streak", "streak_days": days},
                )
    except Exception:
        logger.exception(
            "Could not record the %s-day streak in the group feeds of user %s",
            days,
            instance.user_id,
        )
