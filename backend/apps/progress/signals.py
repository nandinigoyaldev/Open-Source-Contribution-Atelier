import logging

from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import DailyActivity, ExerciseAttempt, LessonProgress, UserBadge
from .streak_engine import get_user_local_date

logger = logging.getLogger(__name__)


def update_user_streak(user, *, activity_type=None):
    """Record signal-driven activity through the shared, freeze-aware ledger."""
    DailyActivity.log_and_update_streak(
        user=user,
        date=get_user_local_date(user),
        activity_type=activity_type,
    )


@receiver(post_save, sender=LessonProgress)
def on_lesson_completed(sender, instance, created, **kwargs):
    if not instance.completed:
        return

    if not created:
        try:
            previous = LessonProgress.objects.only("completed").get(pk=instance.pk)
            update_fields = kwargs.get("update_fields")
            if update_fields is not None and "completed" not in update_fields:
                return
        except LessonProgress.DoesNotExist:
            pass

    # --- UPDATE STREAK ---
    try:
        update_user_streak(instance.user, activity_type="lesson")
    except Exception as exc:
        logger.error("Failed to update user streak: %s", exc)

    # Evaluate achievements on lesson completion - Wrapped in on_commit to prevent mid-transaction evaluation
    try:
        from django_q.tasks import async_task

        transaction.on_commit(
            lambda: async_task(
                "apps.progress.tasks.evaluate_achievements_task", instance.user.id
            )
        )
    except Exception as exc:
        logger.error("Failed to enqueue achievement evaluation: %s", exc)


@receiver(post_save, sender=ExerciseAttempt)
def on_exercise_attempt(sender, instance, created, **kwargs):
    if instance.is_correct:
        # --- UPDATE STREAK ---
        try:
            update_user_streak(instance.user, activity_type="exercise")
        except Exception as exc:
            logger.error("Failed to update user streak: %s", exc)

        try:
            from django_q.tasks import async_task

            transaction.on_commit(
                lambda: async_task(
                    "apps.progress.tasks.evaluate_achievements_task", instance.user.id
                )
            )
        except Exception as exc:
            logger.error("Failed to evaluate achievements: %s", exc)


@receiver(post_save, sender=UserBadge)
def on_user_badge_awarded(sender, instance, created, **kwargs):
    if created:
        from apps.progress.services.badge_generator import mint_badge_artifact

        mint_badge_artifact(instance)
