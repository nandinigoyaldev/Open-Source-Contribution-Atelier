from __future__ import annotations

import uuid

from django.conf import settings
from django.contrib.auth.models import User
from django.core.exceptions import ObjectDoesNotExist
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from apps.content.models import Exercise, Lesson
from apps.organizations.models import Organization

STREAK_MILESTONES = [
    {"days": 3, "multiplier": 1.1, "label": "3-Day Streak"},
    {"days": 7, "multiplier": 1.25, "label": "1-Week Streak"},
    {"days": 14, "multiplier": 1.5, "label": "2-Week Streak"},
    {"days": 30, "multiplier": 2.0, "label": "1-Month Streak"},
]



class CodeSubmission(models.Model):
    objects = models.Manager()
    id: int

    class Status(models.TextChoices):
        PENDING_REVIEW = "pending_review", "Pending Review"
        REVIEWED = "reviewed", "Reviewed"
        ESCALATED = "escalated", "Escalated"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="code_submissions",
    )
    exercise = models.ForeignKey(
        Exercise,
        on_delete=models.CASCADE,
        related_name="submissions",
        null=True,
        blank=True,
    )
    assigned_reviewers = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name="assigned_reviews"
    )
    title = models.CharField(max_length=255)
    code_snippet = models.TextField()
    description = models.TextField(blank=True)
    status = models.CharField(
        max_length=25,
        choices=Status.choices,
        default=Status.PENDING_REVIEW,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} by {self.user.username}"


class PlagiarismReport(models.Model):
    """Model to store plagiarism detection results for a code submission.

    Fields correspond to the migration that creates this table.
    """

    objects = models.Manager()
    submission = models.ForeignKey(
        CodeSubmission, on_delete=models.CASCADE, related_name="plagiarism_reports"
    )
    matched_submission = models.ForeignKey(
        CodeSubmission, on_delete=models.CASCADE, related_name="matched_in_reports"
    )
    similarity_score = models.FloatField()
    is_flagged = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-similarity_score"]
        unique_together = ("submission", "matched_submission")

    def __str__(self):
        return f"PlagiarismReport(submission={self.submission.id}, matched={self.matched_submission.id}, score={self.similarity_score})"


class PeerReview(models.Model):
    objects = models.Manager()
    submission = models.ForeignKey(
        CodeSubmission, on_delete=models.CASCADE, related_name="reviews"
    )
    reviewer = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="given_reviews"
    )
    feedback = models.TextField()
    rating = models.PositiveIntegerField(default=5)
    is_approved = models.BooleanField(default=True)
    is_hidden = models.BooleanField(default=False)
    points_earned = models.PositiveIntegerField(default=10)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("submission", "reviewer")
        ordering = ["-created_at"]

    def __str__(self):
        return f"Review by {self.reviewer.username} for {self.submission.title}"


class XPMultiplierEvent(models.Model):
    name = models.CharField(max_length=255)
    multiplier = models.FloatField(default=1.5)
    start_time = models.DateTimeField()
    end_time = models.DateTimeField()
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-start_time"]

    def __str__(self):
        return f"{self.name} ({self.multiplier}x)"

    @classmethod
    def get_active_multiplier(cls) -> float:
        now = timezone.now()
        active_event = cls.objects.filter(
            is_active=True, start_time__lte=now, end_time__gte=now
        ).first()
        return active_event.multiplier if active_event else 1.0


class Badge(models.Model):
    class DoesNotExist(ObjectDoesNotExist):
        pass

    objects = models.Manager()
    name = models.CharField(max_length=120)
    slug = models.SlugField(unique=True)
    description = models.TextField()
    category = models.CharField(max_length=100, default="general")
    icon_asset_url = models.URLField(blank=True, default="")


class UserBadge(models.Model):
    class DoesNotExist(ObjectDoesNotExist):
        pass

    objects = models.Manager()
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="earned_badges"
    )
    badge = models.ForeignKey(Badge, on_delete=models.CASCADE, related_name="earned_by")
    earned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        # Upgraded to modern UniqueConstraint for stricter DB-level locking
        constraints = [
            models.UniqueConstraint(
                fields=["user", "badge"], name="unique_user_badge_award"
            )
        ]


class MintedBadge(models.Model):
    user_badge = models.OneToOneField(
        UserBadge, on_delete=models.CASCADE, related_name="minted_artifact"
    )
    badge_uuid = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    score = models.PositiveIntegerField()
    metadata = models.JSONField(default=dict)
    signature = models.CharField(max_length=64)
    issued_at = models.DateTimeField()
    is_revoked = models.BooleanField(default=False)

    class Meta:
        ordering = ["-issued_at"]


class XPEvent(models.Model):
    """Tracks XP changes for a user from various source actions."""

    SOURCE_CHOICES = [
        ("lesson", "Lesson"),
        ("exercise", "Exercise"),
        ("pr", "Pull Request"),
        ("issue", "Issue"),
        ("review", "Review"),
        ("badge", "Badge"),
        ("shop", "Shop Purchase"),
        ("milestone", "Milestone Track"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="xp_events"
    )
    source_type = models.CharField(max_length=20, choices=SOURCE_CHOICES)
    source_id = models.PositiveIntegerField(null=True, blank=True)
    base_points = models.PositiveIntegerField()
    multiplier = models.FloatField(default=1.0)
    xp_delta = models.IntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "source_type"], name="idx_xp_user_source"),
            models.Index(fields=["-created_at"], name="idx_xp_created_desc"),
            models.Index(fields=["user", "created_at"], name="idx_xp_user_created"),
        ]
        constraints = [
            models.CheckConstraint(
                # Django 5.0 requires `check`; the installed stubs only expose `condition`.
                check=models.Q(base_points__gte=0)  # type: ignore[call-arg]
                & models.Q(base_points__lte=1000),
                name="base_points_range_constraint",
            )
        ]

    def __str__(self):
        return f"XPEvent(user={self.user.username}, source={self.source_type}, delta={self.xp_delta})"


class LessonProgressSync(models.Model):
    """Idempotency ledger for lesson progress sync requests.

    Stores the result snapshot for a single (user, lesson, idempotency_key)
    so that client retries or out-of-order delivery do not re-apply the
    multiplier / side-effects.
    """

    objects = models.Manager()

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="lesson_progress_syncs",
    )
    lesson = models.ForeignKey(
        Lesson,
        on_delete=models.CASCADE,
        related_name="progress_syncs",
    )

    idempotency_key = models.CharField(max_length=255)

    # Snapshot of applied state
    completed = models.BooleanField(default=False)
    base_score = models.PositiveIntegerField(default=0)
    multiplier_applied = models.FloatField(default=1.0)
    score = models.PositiveIntegerField(
        default=0,
        validators=[
            MinValueValidator(0),
            MaxValueValidator(1000),
        ],
    )

    client_timestamp_ms = models.BigIntegerField(null=True, blank=True)

    # When the server applied this sync item
    server_updated_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "lesson", "idempotency_key"],
                name="unique_user_lesson_sync_key",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "lesson"], name="idx_lp_sync_user_lesson"),
            models.Index(fields=["idempotency_key"], name="idx_lp_sync_key"),
        ]


class LessonProgress(models.Model):
    objects = models.Manager()
    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, null=True, blank=True
    )
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE)
    completed = models.BooleanField(default=False)
    score = models.PositiveIntegerField(default=0)
    base_score = models.PositiveIntegerField(default=0)
    multiplier_applied = models.FloatField(default=1.0)
    attempt_count = models.PositiveIntegerField(default=0)
    attempt_count = models.IntegerField(default=0)
    # Goes up by one on every applied write. Clients send back the value they
    # last saw, see services/progress_versioning.py.
    version = models.IntegerField(
        db_default=1,  # pyright: ignore[reportArgumentType]
        editable=False,
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "lesson"],
                name="unique_user_lesson_progress",
            ),
        ]
        indexes = [
            models.Index(
                fields=["user", "completed"], name="idx_progress_user_completed"
            ),
            models.Index(fields=["user", "score"], name="idx_progress_user_score"),
            models.Index(
                fields=["user", "-updated_at"], name="idx_progress_user_updated"
            ),
            models.Index(fields=["updated_at"], name="idx_progress_updated"),
        ]


class ExerciseAttempt(models.Model):
    objects = models.Manager()
    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, null=True, blank=True
    )
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    exercise = models.ForeignKey(Exercise, on_delete=models.CASCADE)
    submitted_command = models.CharField(max_length=255, default="")
    is_correct = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(
                fields=["user", "exercise", "is_correct"],
                name="idx_ex_attempt_user_correct",
            ),
            models.Index(
                fields=["user", "-created_at"], name="idx_ex_attempt_user_time"
            ),
        ]


class HelpRequest(models.Model):
    class DoesNotExist(ObjectDoesNotExist):
        pass

    objects = models.Manager()

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        RESOLVED = "resolved", "Resolved"

    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, null=True, blank=True
    )

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="help_requests"
    )
    lesson = models.ForeignKey(
        Lesson, on_delete=models.CASCADE, related_name="help_requests"
    )
    message = models.TextField()
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.OPEN, db_index=True
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "status"], name="idx_help_req_user_status"),
            models.Index(
                fields=["status", "-created_at"], name="idx_help_req_status_time"
            ),
        ]


class QuizAttempt(models.Model):
    class DoesNotExist(ObjectDoesNotExist):
        pass

    objects = models.Manager()
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="quiz_attempts"
    )
    question_id = models.CharField(max_length=255)
    question_text = models.TextField()
    selected_answer = models.CharField(max_length=255)
    correct_answer = models.CharField(max_length=255)
    is_correct = models.BooleanField(default=False)
    time_taken_seconds = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "is_correct"], name="idx_quiz_user_correct"),
        ]

    def __str__(self):
        return f"{self.user.username} - {self.question_id} - {'✓' if self.is_correct else '✗'}"
class Certificate(models.Model):
    class DoesNotExist(ObjectDoesNotExist):
        pass

    objects = models.Manager()

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="certificates",
    )

    course_name = models.CharField(
        max_length=255,
        default="Open Source Contribution Course",
    )

    verification_hash = models.CharField(
    max_length=64,
    unique=True,
    default=uuid.uuid4,  # type: ignore[arg-type]
    db_index=True,
)

    issued_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-issued_at"]

    def __str__(self):
        return f"Certificate for {self.user.username} - {self.verification_hash}"

class StreakProfile(models.Model):
    """Tracks daily coding streaks for a user."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="streak_profile",
    )
    current_streak = models.PositiveIntegerField(default=0)
    longest_streak = models.PositiveIntegerField(default=0)
    last_activity_date = models.DateField(null=True, blank=True)
    streak_freezes = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def current_multiplier(self) -> float:
        from apps.progress.streak_engine import StreakEngine

        return StreakEngine.get_multiplier_for_streak(self.current_streak)

    class Meta:
        indexes = [
            models.Index(
                fields=["user", "current_streak"], name="idx_streak_user_current"
            ),
        ]

    def __str__(self):
        return f"{self.user.username} - {self.current_streak} day streak"


class StreakFreezeInventory(models.Model):
    """
    Lifetime freeze token counters for one user.

    The tokens held right now are ``StreakProfile.streak_freezes``.
    """

    objects = models.Manager()

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="streak_freeze_inventory",
    )
    total_earned = models.PositiveIntegerField(
        default=0  # pyright: ignore[reportArgumentType]
    )
    total_redeemed = models.PositiveIntegerField(
        default=0  # pyright: ignore[reportArgumentType]
    )
    total_used = models.PositiveIntegerField(
        default=0  # pyright: ignore[reportArgumentType]
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"StreakFreezeInventory(user={self.user_id})"  # pyright: ignore[reportAttributeAccessIssue]


class StreakFreezeLedger(models.Model):
    """One row for every freeze token gained or used. Rows are never edited."""

    class EntryType(models.TextChoices):
        WEEKLY_GOAL = "weekly_goal", "Earned from weekly goal"
        XP_REDEEM = "xp_redeem", "Redeemed with XP"
        SHOP_PURCHASE = "shop_purchase", "Bought in the shop"
        CONSUMED = "consumed", "Used on a missed day"

    objects = models.Manager()

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="streak_freeze_ledger",
    )
    entry_type = models.CharField(max_length=20, choices=EntryType.choices)
    delta = models.SmallIntegerField()
    balance_after = models.PositiveIntegerField()
    xp_spent = models.PositiveIntegerField(
        default=0  # pyright: ignore[reportArgumentType]
    )
    protected_date = models.DateField(null=True, blank=True)
    week_start = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            # NULLs never collide, so these only apply to the rows that set them.
            models.UniqueConstraint(
                fields=["user", "protected_date"], name="unique_freeze_per_date"
            ),
            models.UniqueConstraint(
                fields=["user", "week_start"], name="unique_freeze_per_week"
            ),
        ]

    def __str__(self):
        return (
            f"StreakFreezeLedger(user={self.user_id}, "  # pyright: ignore[reportAttributeAccessIssue]
            f"{self.entry_type} {self.delta:+d})"
        )


class StreakRecoveryPlan(models.Model):
    """Tracks a user's progress toward recovering a lost streak on a specific day."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="streak_recovery_plan",
    )
    target_date = models.DateField()
    previous_streak = models.PositiveIntegerField(default=0)

    quiz_target = models.PositiveIntegerField(default=1)
    quiz_progress = models.PositiveIntegerField(default=0)

    reading_target = models.PositiveIntegerField(default=15)
    reading_progress = models.PositiveIntegerField(default=0)

    code_target = models.PositiveIntegerField(default=1)
    code_progress = models.PositiveIntegerField(default=0)

    is_completed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "target_date"], name="idx_recovery_user_date"),
        ]

    def __str__(self):
        return f"StreakRecoveryPlan(user={self.user.username}, date={self.target_date}, completed={self.is_completed})"


class DailyActivity(models.Model):
    """Deterministic ledger of meaningful user activity on a local date."""

    class DoesNotExist(ObjectDoesNotExist):
        pass

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="daily_activities",
    )
    user_id: int
    date = models.DateField()
    activity_type = models.CharField(max_length=64, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "date"], name="unique_user_daily_activity"
            )
        ]
        indexes = [
            models.Index(fields=["user", "date"], name="idx_daily_activity_user_date"),
            models.Index(fields=["-date"], name="idx_daily_activity_date_desc"),
        ]

    def __str__(self):
        return f"DailyActivity(user={self.user_id}, date={self.date}, type={self.activity_type})"

    @classmethod
    def log_and_update_streak(
        cls, *, user: User, date, activity_type: str | None = None
    ):
        """Create a DailyActivity row for (user, date) if missing, then update streak.

        Returns (created: bool, streak_profile: StreakProfile).
        """
        from datetime import datetime

        from django.db import transaction

        from apps.progress.services.streak_engine import cover_missed_days
        from apps.progress.streak_engine import get_user_local_date

        if isinstance(date, datetime):
            date = get_user_local_date(user, date)

        # Ensure deterministic behavior under concurrency.
        with transaction.atomic():
            streak_profile, _ = StreakProfile.objects.select_for_update().get_or_create(
                user=user
            )
            _, created = cls.objects.get_or_create(
                user=user,
                date=date,
                defaults={"activity_type": activity_type},
            )

            # Older signal writers and StreakEngine may have counted this date
            # before it was recorded in the activity ledger.
            if created and streak_profile.last_activity_date != date:
                yesterday = date - timezone.timedelta(days=1)
                yesterday_exists = cls.objects.filter(
                    user=user, date=yesterday
                ).exists()

                if yesterday_exists:
                    streak_profile.current_streak += 1
                else:
                    last = streak_profile.last_activity_date
                    if last and date > last and cover_missed_days(streak_profile, date):
                        streak_profile.current_streak += 1
                    else:
                        streak_profile.current_streak = 1

                streak_profile.last_activity_date = date
                streak_profile.longest_streak = max(
                    streak_profile.longest_streak, streak_profile.current_streak
                )
                streak_profile.save(
                    update_fields=[
                        "current_streak",
                        "longest_streak",
                        "last_activity_date",
                        "streak_freezes",
                        "updated_at",
                    ]
                )

            return created, streak_profile


class LessonBookmark(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="bookmarks"
    )
    lesson = models.ForeignKey(
        "content.Lesson", on_delete=models.CASCADE, related_name="bookmarks"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        unique_together = [("user", "lesson")]

    def __str__(self):
        return f"{self.user.username} - {self.lesson.slug}"


class UserNote(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lesson_notes"
    )
    lesson = models.ForeignKey(
        "content.Lesson", on_delete=models.CASCADE, related_name="lesson_notes"
    )
    content = models.TextField()
    tags = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Note by {self.user.username} for {self.lesson.slug}"


class Season(models.Model):
    name = models.CharField(max_length=255)
    slug = models.SlugField(unique=True)
    description = models.TextField(blank=True)
    start_date = models.DateField()
    end_date = models.DateField()
    is_active = models.BooleanField(default=True)
    xp_boost_multiplier = models.FloatField(default=1.0)
    boost_activity_type = models.CharField(
        max_length=50,
        blank=True,
        null=True,
        choices=[
            ("lesson", "Lesson"),
            ("exercise", "Exercise"),
            ("pr", "Pull Request"),
            ("issue", "Issue"),
            ("review", "Review"),
        ],
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-start_date"]

    def __str__(self):
        return self.name


class TrackMilestone(models.Model):
    season = models.ForeignKey(
        Season, on_delete=models.CASCADE, related_name="milestones"
    )
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    activity_type = models.CharField(
        max_length=50,
        choices=[
            ("lesson", "Lesson completions"),
            ("exercise", "Exercise completions"),
            ("xp", "Total XP earned"),
        ],
        default="xp",
    )
    target_value = models.PositiveIntegerField(default=100)
    xp_boost = models.PositiveIntegerField(
        default=0, help_text="One-time XP bonus awarded on completing this milestone."
    )
    badge = models.ForeignKey(
        Badge,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="milestones",
    )

    class Meta:
        ordering = ["target_value"]

    def __str__(self):
        return f"{self.season.name} - {self.name} (Target: {self.target_value} {self.activity_type})"


class UserMilestoneCompletion(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="milestone_completions",
    )
    milestone = models.ForeignKey(
        TrackMilestone, on_delete=models.CASCADE, related_name="completions"
    )
    completed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "milestone"], name="unique_user_milestone_completion"
            )
        ]

    def __str__(self):
        return f"{self.user.username} completed {self.milestone.name}"


class LeaderboardRank(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.DO_NOTHING,
        primary_key=True,
    )
    total_xp = models.IntegerField()
    rank = models.IntegerField()

    class Meta:
        managed = False
        db_table = "progress_leaderboard_mv"
        ordering = ["rank"]


class WeeklyGoal(models.Model):
    """Tracks weekly learning goals (lessons, XP, minutes) per user per week."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="weekly_goals",
    )
    user_id: int
    week_start_date = models.DateField(db_index=True)
    target_lessons = models.PositiveIntegerField(default=5)
    target_xp = models.PositiveIntegerField(default=500)
    target_minutes = models.PositiveIntegerField(default=120)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-week_start_date"]
        constraints = [
            models.UniqueConstraint(
                fields=["user", "week_start_date"], name="unique_user_weekly_goal"
            )
        ]

    def __str__(self):
        return f"WeeklyGoal(user={self.user_id}, week={self.week_start_date})"

    @classmethod
    def get_or_create_current(cls, user) -> "WeeklyGoal":
        today = timezone.now().date()
        week_start = today - timezone.timedelta(days=today.weekday())
        goal, _ = cls.objects.get_or_create(
            user=user,
            week_start_date=week_start,
            defaults={
                "target_lessons": 5,
                "target_xp": 500,
                "target_minutes": 120,
            },
        )
        return goal


class WeeklyDigestLog(models.Model):
    """Tracks which users have already received the weekly digest for a given week."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="weekly_digest_logs",
    )
    week_start = models.DateField(
        help_text="Monday of the ISO week this digest covers."
    )
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "week_start")
        ordering = ["-sent_at"]

    def __str__(self):
        return f"Digest for {self.user.username} — week of {self.week_start}"


class LeaderboardArchive(models.Model):
    """Stores historical monthly leaderboard snapshots per user."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="leaderboard_archives",
    )
    year = models.PositiveIntegerField()
    month = models.PositiveIntegerField()
    month_key = models.CharField(max_length=20, db_index=True)
    rank = models.PositiveIntegerField()
    monthly_xp = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-year", "-month", "rank"]
        unique_together = ("user", "year", "month")

    def __str__(self):
        return f"LeaderboardArchive(user={self.user.username}, period={self.month_key}, rank={self.rank}, xp={self.monthly_xp})"


class ProgressBufferDeadLetter(models.Model):
    id: int

    STATUS_PENDING, STATUS_REPLAYED, STATUS_DISCARDED = (
        "pending",
        "replayed",
        "discarded",
    )
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_REPLAYED, "Replayed"),
        (STATUS_DISCARDED, "Discarded"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="progress_dead_letters",
    )
    activity_type = models.CharField(max_length=64, default="lesson", db_index=True)
    source_id = models.CharField(max_length=255, db_index=True)
    payload = models.JSONField(default=dict)
    retry_count = models.PositiveIntegerField(default=0)
    error_message = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=32, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True
    )
    replayed = models.BooleanField(default=False)
    replayed_at = models.DateTimeField(null=True, blank=True)
    replayed_by = models.CharField(max_length=150, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"DLQ #{self.id} for user {self.user.username} ({self.activity_type}:{self.source_id}) - [{self.status}]"

    def replay(self, operator: str = "system") -> bool:
        if self.status == self.STATUS_REPLAYED and self.replayed:
            return True
        from apps.progress.services.progress_batch_service import (
            process_bulk_progress_updates,
        )

        clean = {k: v for k, v in self.payload.items() if not k.startswith("_")}
        if "lesson_slug" not in clean and self.source_id:
            clean["lesson_slug"] = self.source_id
        process_bulk_progress_updates(self.user, [clean])
        self.replayed, self.replayed_at, self.replayed_by, self.status = (
            True,
            timezone.now(),
            operator,
            self.STATUS_REPLAYED,
        )
        self.save(
            update_fields=[
                "replayed",
                "replayed_at",
                "replayed_by",
                "status",
                "updated_at",
            ]
        )
        return True

    def discard(self, operator: str = "system", reason: str = "") -> None:
        self.status = self.STATUS_DISCARDED
        if reason:
            self.error_message = (
                f"{self.error_message}\nDiscarded by {operator}: {reason}".strip()
            )
        self.replayed_by = operator
        self.save(
            update_fields=["status", "error_message", "replayed_by", "updated_at"]
        )


class RewardTransactionSaga(models.Model):
    """
    Two-Phase Commit / Saga state journal for distributed cross-table
    financial reward and XP batch allocations.

    States:
      - PREPARING: Saga initiated, steps currently executing.
      - COMMITTED: All steps completed successfully and committed.
      - COMPENSATING: A step failed; compensation rollbacks are actively running.
      - ABORTED: Compensation completed; all executed steps rolled back.
    """

    class Status(models.TextChoices):
        PREPARING = "PREPARING", "Preparing"
        COMMITTED = "COMMITTED", "Committed"
        COMPENSATING = "COMPENSATING", "Compensating"
        ABORTED = "ABORTED", "Aborted"

    saga_id = models.CharField(max_length=64, unique=True, db_index=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reward_sagas",
    )
    user_id: int
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PREPARING,
        db_index=True,
    )
    action_type = models.CharField(max_length=100, default="batch_reward_allocation")
    payload = models.JSONField(default=dict, blank=True)
    step_states = models.JSONField(default=list, blank=True)
    error_message = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "status"], name="idx_reward_saga_user_status"),
            models.Index(
                fields=["status", "-created_at"], name="idx_reward_saga_status_created"
            ),
        ]

    def __str__(self):
        return f"RewardTransactionSaga(saga_id={self.saga_id}, user={self.user_id}, status={self.status})"


class FinancialReward(models.Model):
    """
    Cross-table financial reward allocation entity (cash, credits, vouchers, or grants).
    Created and updated via 2PC / Saga orchestrator steps.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        ALLOCATED = "allocated", "Allocated"
        REVOKED = "revoked", "Revoked"
        REFUNDED = "refunded", "Refunded"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="financial_rewards",
    )
    id: int
    user_id: int
    saga_id = models.CharField(max_length=64, blank=True, default="", db_index=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=10, default="USD")
    source_type = models.CharField(max_length=50, default="challenge_reward")
    source_id = models.CharField(max_length=100, blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ALLOCATED,
        db_index=True,
    )
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["user", "status"], name="idx_fin_reward_user_status"),
            models.Index(fields=["saga_id"], name="idx_fin_reward_saga_id"),
        ]

    def __str__(self):
        return f"FinancialReward(id={self.id}, user={self.user_id}, amount={self.amount} {self.currency}, status={self.status})"


class ChallengeRating(models.Model):
    """Glicko-2 difficulty rating of one challenge, see adaptive_difficulty."""

    objects = models.Manager()

    challenge_type = models.CharField(max_length=32)
    challenge_id = models.CharField(max_length=64)
    rating = models.FloatField(default=1500.0)  # pyright: ignore[reportArgumentType]
    deviation = models.FloatField(default=350.0)  # pyright: ignore[reportArgumentType]
    volatility = models.FloatField(default=0.06)  # pyright: ignore[reportArgumentType]
    games = models.PositiveIntegerField(
        default=0  # pyright: ignore[reportArgumentType]
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["challenge_type", "challenge_id"],
                name="unique_challenge_rating",
            )
        ]

    def __str__(self):
        return f"ChallengeRating({self.challenge_type}:{self.challenge_id})"


class AdaptiveAttempt(models.Model):
    """One opted in learner's run at one challenge: clock, hints and failures."""

    objects = models.Manager()

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="adaptive_attempts",
    )
    challenge_type = models.CharField(max_length=32)
    challenge_id = models.CharField(max_length=64)
    level = models.CharField(max_length=16)
    started_at = models.DateTimeField(null=True, blank=True)
    solved_at = models.DateTimeField(null=True, blank=True)
    hints_used = models.PositiveSmallIntegerField(
        default=0  # pyright: ignore[reportArgumentType]
    )
    submissions = models.PositiveIntegerField(
        default=0  # pyright: ignore[reportArgumentType]
    )
    failed_attempts = models.PositiveIntegerField(
        default=0  # pyright: ignore[reportArgumentType]
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "challenge_type", "challenge_id"],
                name="unique_adaptive_attempt",
            )
        ]

    def __str__(self):
        return (
            f"AdaptiveAttempt({self.challenge_type}:{self.challenge_id}, "
            f"user={self.user_id})"  # pyright: ignore[reportAttributeAccessIssue]
        )
