"""Deterministic leaderboard ordering over the XP ledger."""

from django.db.models import F, Max, Q, Sum

from apps.progress.models import XPEvent


def ranked_scores():
    """Rank current balances by XP, then when each balance was reached.

    A zero-point event does not change the score. For a user with only
    zero-point events there is no score change, so rank them last among ties.
    """
    return (
        XPEvent.objects.values("user_id")
        .annotate(
            total_xp=Sum("xp_delta"),
            reached_at=Max("created_at", filter=~Q(xp_delta=0)),
        )
        .order_by("-total_xp", F("reached_at").asc(nulls_last=True), "user_id")
    )
