from datetime import timedelta

import pytest
from django.utils import timezone

from apps.gamification.leaderboard import ranked_scores
from apps.progress.models import XPEvent

pytestmark = pytest.mark.django_db


def award(user, points, when):
    event = XPEvent.objects.create(
        user=user, source_type="lesson", base_points=points, xp_delta=points
    )
    XPEvent.objects.filter(pk=event.pk).update(created_at=when)


def test_two_way_tie_uses_time_of_final_score(django_user_model):
    late = django_user_model.objects.create_user(username="late")
    early = django_user_model.objects.create_user(username="early")
    now = timezone.now()
    award(late, 5, now - timedelta(days=1))
    award(early, 10, now)
    award(late, 5, now + timedelta(days=1))
    award(early, 0, now + timedelta(days=2))

    assert list(ranked_scores().values_list("user_id", flat=True)) == [
        early.pk,
        late.pk,
    ]


def test_three_way_tie_is_stable_across_requests(django_user_model):
    a, b, c, leader = [
        django_user_model.objects.create_user(username=name)
        for name in ("a", "b", "c", "leader")
    ]
    now = timezone.now()
    award(b, 10, now)
    award(a, 10, now)
    award(c, 10, now - timedelta(days=1))
    award(leader, 11, now + timedelta(days=1))

    for _ in range(2):
        assert list(ranked_scores().values_list("user_id", flat=True)) == [
            leader.pk,
            c.pk,
            a.pk,
            b.pk,
        ]
