"""
Recording and aggregating where learners leave a lesson.
"""

from datetime import timedelta

from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from .models import LessonStepReach

# Without activity for this long, an unfinished lesson counts as abandoned.
INACTIVITY_TIMEOUT = timedelta(minutes=30)
# Smaller groups are withheld so that individual learners cannot be picked out.
MIN_GROUP_SIZE = 5
MAX_STEPS = 100


def record_step(user, lesson_slug, step, step_count, completed=False):
    with transaction.atomic():  # pyright: ignore[reportGeneralTypeIssues]
        reach, created = LessonStepReach.objects.select_for_update().get_or_create(
            user=user,
            lesson_slug=lesson_slug,
            defaults={
                "furthest_step": step,
                "step_count": step_count,
                "completed": completed,
            },
        )
        if created:
            return reach

        # Section numbers from an older version of the lesson are not comparable.
        if reach.step_count != step_count:
            reach.furthest_step = step
            reach.step_count = step_count
        else:
            reach.furthest_step = max(reach.furthest_step, step)
        reach.completed = reach.completed or completed
        reach.last_seen_at = timezone.now()
        reach.save()
        return reach


def summarize_lesson(lesson_slug):
    rows = LessonStepReach.objects.filter(lesson_slug=lesson_slug)
    summary = {
        "lesson_slug": lesson_slug,
        "min_group_size": MIN_GROUP_SIZE,
        "inactivity_timeout_minutes": int(INACTIVITY_TIMEOUT.total_seconds() // 60),
        "enough_data": False,
        "learners": None,
        "steps": [],
    }

    # The lesson's current shape is the one most learners have seen.
    shape = (
        rows.values("step_count")
        .annotate(learners=Count("id"))
        .order_by("-learners", "-step_count")
        .first()
    )
    if shape is None or shape["learners"] < MIN_GROUP_SIZE:
        return summary

    stopped = dict(
        rows.filter(
            step_count=shape["step_count"],
            completed=False,
            last_seen_at__lt=timezone.now() - INACTIVITY_TIMEOUT,
        )
        .values_list("furthest_step")
        .annotate(learners=Count("id"))
    )

    steps = []
    for index in range(shape["step_count"]):
        count = stopped.get(index, 0)
        hidden = 0 < count < MIN_GROUP_SIZE
        steps.append(
            {"step": index, "stopped": None if hidden else count, "hidden": hidden}
        )

    summary.update(enough_data=True, learners=shape["learners"], steps=steps)
    return summary
