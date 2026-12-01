import logging

from django.contrib.auth import get_user_model
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

User = get_user_model()

from apps.core.tasks import invalidate_tag_task

logger = logging.getLogger(__name__)


def _safe_delay(tag: str):
    try:
        invalidate_tag_task.delay(tag)
    except Exception as e:
        logger.warning("Could not dispatch invalidate_tag_task for %s: %s", tag, e)


def get_model_safe(app_label, model_name):
    from django.apps import apps

    try:
        return apps.get_model(app_label, model_name)
    except Exception as e:
        logger.warning("Caught exception: %s", e)
        return None


# 1. Lesson signals
Lesson = get_model_safe("content", "Lesson")
if Lesson:

    @receiver([post_save, post_delete], sender=Lesson)
    def on_lesson_changed(sender, instance, **kwargs):
        slug = getattr(instance, "slug", "")
        if slug:
            _safe_delay(f"lesson:{slug}")
        _safe_delay("curriculum")


# 2. LessonProgress signals
LessonProgress = get_model_safe("progress", "LessonProgress")
if LessonProgress:

    @receiver([post_save, post_delete], sender=LessonProgress)
    def on_progress_changed(sender, instance, **kwargs):
        user_id = getattr(instance, "user_id", None)
        # If user relation object
        if user_id and not isinstance(user_id, int) and hasattr(user_id, "id"):
            user_id = user_id.id
        elif hasattr(instance, "user") and instance.user:
            user_id = instance.user.id

        if user_id:
            _safe_delay(f"user:{user_id}")
        _safe_delay("leaderboard:weekly")
        _safe_delay("leaderboard:alltime")


# 3. User signals
# User columns that the cached leaderboard pages depend on.
LEADERBOARD_USER_FIELDS = frozenset({"username", "is_staff"})


@receiver([post_save, post_delete], sender=User)
def on_user_changed(sender, instance, **kwargs):
    _safe_delay(f"user:{instance.id}")
    update_fields = kwargs.get("update_fields")
    if update_fields is not None and not LEADERBOARD_USER_FIELDS.intersection(
        update_fields
    ):
        # Partial saves such as the last_login write on sign-in do not change
        # anything the leaderboards show, so keep their cached pages.
        return
    _safe_delay("leaderboard:*")


# 4. Badge changes
UserBadge = get_model_safe("progress", "UserBadge")
if UserBadge:

    @receiver([post_save, post_delete], sender=UserBadge)
    def on_user_badge_changed(sender, instance, **kwargs):
        user_id = getattr(instance, "user_id", None)
        if not isinstance(user_id, int) and hasattr(instance, "user") and instance.user:
            user_id = instance.user.id
        if user_id:
            _safe_delay(f"user:{user_id}")


# 5. Streak changes
Streak = get_model_safe("gamification", "Streak")
if Streak:

    @receiver([post_save, post_delete], sender=Streak)
    def on_streak_changed(sender, instance, **kwargs):
        user_id = getattr(instance, "user_id", None)
        if not isinstance(user_id, int) and hasattr(instance, "user") and instance.user:
            user_id = instance.user.id
        if user_id:
            _safe_delay(f"user:{user_id}")


StreakProfile = get_model_safe("progress", "StreakProfile")
if StreakProfile:

    @receiver([post_save, post_delete], sender=StreakProfile)
    def on_streak_profile_changed(sender, instance, **kwargs):
        user_id = getattr(instance, "user_id", None)
        if not isinstance(user_id, int) and hasattr(instance, "user") and instance.user:
            user_id = instance.user.id
        if user_id:
            _safe_delay(f"user:{user_id}")
