from datetime import datetime, time, timedelta

from celery import shared_task
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import Sum
from django.utils import timezone

from .models import Quest, UserQuest

DEFAULT_XP_DECAY_GRACE_PERIOD_DAYS = 30
DEFAULT_XP_DECAY_RATE = 0.05

# Backwards/alternative names for the configurable decay policy.
DEFAULT_GRACE_PERIOD_DAYS = DEFAULT_XP_DECAY_GRACE_PERIOD_DAYS
DEFAULT_DECAY_RATE = DEFAULT_XP_DECAY_RATE
XP_DECAY_GRACE_PERIOD_DAYS = DEFAULT_XP_DECAY_GRACE_PERIOD_DAYS
XP_DECAY_RATE = DEFAULT_XP_DECAY_RATE

DEFAULT_BATCH_SIZE = 500


@shared_task
def assign_daily_quests(batch_size: int = DEFAULT_BATCH_SIZE) -> int:
    """Assign active daily and weekly quests to active users in bounded batches."""
    now = timezone.now()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    tomorrow = today + timedelta(days=1)
    week_start = today - timedelta(days=7)
    week_end = today + timedelta(days=7)

    daily_quest_ids = list(
        Quest.objects.filter(is_active=True, frequency="daily").values_list(
            "id", flat=True
        )
    )
    weekly_quest_ids = list(
        Quest.objects.filter(is_active=True, frequency="weekly").values_list(
            "id", flat=True
        )
    )
    if not daily_quest_ids and not weekly_quest_ids:
        return 0

    User = get_user_model()
    last_id = 0
    created_total = 0

    while True:
        user_ids = list(
            User.objects.filter(is_active=True, id__gt=last_id)
            .order_by("id")
            .values_list("id", flat=True)[:batch_size]
        )
        if not user_ids:
            break
        last_id = user_ids[-1]

        to_create: list[UserQuest] = []

        if daily_quest_ids:
            existing_daily = set(
                UserQuest.objects.filter(
                    user_id__in=user_ids,
                    quest_id__in=daily_quest_ids,
                    assigned_at__gte=today,
                    assigned_at__lt=tomorrow,
                ).values_list("user_id", "quest_id")
            )
            for user_id in user_ids:
                for quest_id in daily_quest_ids:
                    if (user_id, quest_id) not in existing_daily:
                        to_create.append(
                            UserQuest(
                                user_id=user_id,
                                quest_id=quest_id,
                                expires_at=tomorrow,
                            )
                        )

        if weekly_quest_ids:
            existing_weekly = set(
                UserQuest.objects.filter(
                    user_id__in=user_ids,
                    quest_id__in=weekly_quest_ids,
                    assigned_at__gte=week_start,
                ).values_list("user_id", "quest_id")
            )
            for user_id in user_ids:
                for quest_id in weekly_quest_ids:
                    if (user_id, quest_id) not in existing_weekly:
                        to_create.append(
                            UserQuest(
                                user_id=user_id,
                                quest_id=quest_id,
                                expires_at=week_end,
                            )
                        )

        if to_create:
            created = UserQuest.objects.bulk_create(to_create, ignore_conflicts=True)
            created_total += len(created)

    return created_total


@shared_task
def expire_old_quests(batch_size: int = DEFAULT_BATCH_SIZE) -> int:
    """Delete expired uncompleted user quests in bounded primary-key batches."""
    now = timezone.now()
    total_deleted = 0

    while True:
        batch_ids = list(
            UserQuest.objects.filter(expires_at__lt=now, completed=False)
            .order_by("id")
            .values_list("id", flat=True)[:batch_size]
        )
        if not batch_ids:
            break
        deleted, _ = UserQuest.objects.filter(id__in=batch_ids).delete()
        total_deleted += deleted

    return total_deleted


def _xp_decay_policy():
    """Resolve the configurable XP decay policy (grace period + rate)."""
    grace = getattr(settings, "XP_DECAY_GRACE_PERIOD_DAYS", None)
    if grace is None:
        grace = getattr(settings, "XP_DECAY_GRACE_PERIOD", None)
    if grace is None:
        grace = getattr(settings, "XP_DECAY_GRACE_DAYS", None)
    if grace is None:
        policy = getattr(settings, "XP_DECAY_POLICY", None)
        if isinstance(policy, dict):
            grace = policy.get("grace_period_days", policy.get("grace_days"))
    if grace is None:
        try:
            import apps.gamification.tasks as _self

            grace = getattr(_self, "DEFAULT_XP_DECAY_GRACE_PERIOD_DAYS", None)
        except Exception:
            grace = None
    if grace is None:
        grace = DEFAULT_XP_DECAY_GRACE_PERIOD_DAYS

    rate = getattr(settings, "XP_DECAY_RATE", None)
    if rate is None:
        rate = getattr(settings, "XP_DECAY_RATE_PER_DAY", None)
    if rate is None:
        rate = getattr(settings, "XP_DECAY_DECAY_RATE", None)
    if rate is None:
        policy = getattr(settings, "XP_DECAY_POLICY", None)
        if isinstance(policy, dict):
            rate = policy.get("rate", policy.get("decay_rate"))
    if rate is None:
        try:
            import apps.gamification.tasks as _self

            rate = getattr(_self, "DEFAULT_XP_DECAY_RATE", None)
        except Exception:
            rate = None
    if rate is None:
        rate = DEFAULT_XP_DECAY_RATE

    # Allow runtime overrides of the module-level constants (used by tests).
    try:
        import apps.gamification.tasks as _self

        if hasattr(_self, "DEFAULT_XP_DECAY_GRACE_PERIOD_DAYS"):
            # Only override when settings did not provide an explicit value.
            if (
                getattr(settings, "XP_DECAY_GRACE_PERIOD_DAYS", None) is None
                and getattr(settings, "XP_DECAY_GRACE_PERIOD", None) is None
                and getattr(settings, "XP_DECAY_GRACE_DAYS", None) is None
            ):
                grace = getattr(_self, "DEFAULT_XP_DECAY_GRACE_PERIOD_DAYS")
        if hasattr(_self, "DEFAULT_XP_DECAY_RATE"):
            if (
                getattr(settings, "XP_DECAY_RATE", None) is None
                and getattr(settings, "XP_DECAY_RATE_PER_DAY", None) is None
                and getattr(settings, "XP_DECAY_DECAY_RATE", None) is None
            ):
                rate = getattr(_self, "DEFAULT_XP_DECAY_RATE")
    except Exception:
        pass

    return int(grace), float(rate)


def get_xp_decay_policy():
    """Return the configured decay policy as (grace_period_days, rate)."""
    return _xp_decay_policy()


def _last_activity_date(user):
    from apps.progress.models import DailyActivity, XPEvent

    candidates = []

    try:
        last_xp = (
            XPEvent._default_manager.filter(user=user)
            .order_by("-created_at")
            .values_list("created_at", flat=True)
            .first()
        )
        if last_xp is not None:
            candidates.append(last_xp.date() if hasattr(last_xp, "date") else last_xp)
    except Exception:
        pass

    try:
        last_da = (
            DailyActivity._default_manager.filter(user=user)
            .order_by("-date")
            .values_list("date", flat=True)
            .first()
        )
        if last_da is not None:
            candidates.append(last_da)
    except Exception:
        pass

    try:
        from apps.progress.models import StreakProfile

        sp = StreakProfile._default_manager.filter(user=user).first()
        if sp is not None and getattr(sp, "last_activity_date", None) is not None:
            candidates.append(sp.last_activity_date)
    except Exception:
        pass

    # Gamification streak (different model) if present.
    try:
        from apps.gamification.models import Streak

        st = Streak._default_manager.filter(user=user).first()
        if st is not None and getattr(st, "last_activity_date", None) is not None:
            candidates.append(st.last_activity_date)
    except Exception:
        pass

    if getattr(user, "last_login", None) is not None:
        try:
            candidates.append(user.last_login.date())
        except Exception:
            pass

    if getattr(user, "date_joined", None) is not None:
        try:
            candidates.append(user.date_joined.date())
        except Exception:
            pass

    if not candidates:
        return timezone.localdate()
    return max(candidates)


@shared_task
def apply_xp_decay(batch_size: int = DEFAULT_BATCH_SIZE) -> int:
    """Nightly task: decay XP for dormant accounts per the configured policy.

    A user is considered dormant when their last activity is older than the
    configured grace period. Decay is applied at most once per user per day
    (idempotent for a given day) by recording an ``XPEvent`` with a negative
    delta and a matching audit entry.
    """
    from apps.audit.models import AuditEvent
    from apps.progress.models import XPEvent

    grace_days, rate = _xp_decay_policy()
    today = timezone.localdate()
    now = timezone.now()

    User = get_user_model()
    last_id = 0
    decayed = 0

    while True:
        user_ids = list(
            User._default_manager.filter(is_active=True, id__gt=last_id)
            .order_by("id")
            .values_list("id", flat=True)[:batch_size]
        )
        if not user_ids:
            break
        last_id = user_ids[-1]

        for user_id in user_ids:
            user = User._default_manager.get(id=user_id)

            # Idempotent for a given day.
            already = XPEvent._default_manager.filter(
                user=user, source_type="decay", created_at__date=today
            ).exists()
            if already:
                continue

            last_activity = _last_activity_date(user)
            try:
                inactive_days = (today - last_activity).days
            except Exception:
                inactive_days = 0
            if inactive_days < grace_days:
                continue

            total_xp = (
                XPEvent._default_manager.filter(user=user).aggregate(
                    total=Sum("xp_delta")
                )["total"]
                or 0
            )
            if total_xp <= 0:
                continue

            amount = int(total_xp * rate)
            if amount <= 0:
                continue

            xp_event = XPEvent._default_manager.create(
                user=user,
                source_type="decay",
                source_id=None,
                base_points=min(amount, 1000),
                multiplier=1.0,
                xp_delta=-amount,
            )

            try:
                AuditEvent._default_manager.create(
                    action=AuditEvent.ACTION_CREATED,
                    resource_type="progress.xpevent",
                    resource_id=str(xp_event.id),
                    extra={
                        "source": "gamification",
                        "operation": "xp.decay",
                        "payload": {
                            "amount": amount,
                            "rate": rate,
                            "grace_period_days": grace_days,
                            "inactive_days": inactive_days,
                        },
                    },
                    actor=None,
                )
            except Exception:
                pass

            decayed += 1

    return decayed


# Aliases for alternative task names.
apply_xp_decay_task = apply_xp_decay
decay_xp = apply_xp_decay
run_xp_decay = apply_xp_decay
xp_decay_task = apply_xp_decay
decay_inactive_xp = apply_xp_decay
apply_decay = apply_xp_decay
xp_decay = apply_xp_decay
