from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.dashboard.models import PullRequest
from apps.progress.models import Badge, ExerciseAttempt, LessonProgress, UserBadge

BADGE_RULES = {
    "first-steps": {
        "name": "First Steps",
        "description": "Completed your first lesson.",
        "min_lessons": 1,
    },
    "mod-1": {
        "name": "Open Source Explorer",
        "description": "Understand open source mindset and history.",
        "lessons": [
            "what-is-open-source",
            "why-open-source-matters",
            "history-of-open-source",
            "benefits-of-contributing",
            "common-misconceptions",
            "open-source-licenses",
        ],
    },
    "mod-2": {
        "name": "Git Cadet",
        "description": "Initialize repos, commit, and manage local branches.",
        "lessons": [
            "history-of-open-source",
            "benefits-of-contributing",
            "common-misconceptions",
            "open-source-licenses",
            "repositories-and-commits",
            "branches",
            "merging",
            "remotes",
            "git-workflow",
        ],
    },
    "mod-3": {
        "name": "GitHub Knight",
        "description": "Master forks, issues, PRs, and team organizations.",
        "lessons": [
            "github-repositories",
            "forks",
            "pull-requests",
            "issues",
            "discussions",
            "organizations",
        ],
    },
    "mod-4": {
        "name": "Etiquette Master",
        "description": "Practice professional communication and PR workflows.",
        "lessons": [
            "respect-and-communication",
            "read-readme-and-contributing",
            "professional-prs-and-issues",
            "maintainer-review-processes",
        ],
    },
    "mod-5": {
        "name": "First Merge",
        "description": "Practice local-upstream commit pushing.",
        "lessons": [
            "first-contribution-walkthrough",
        ],
    },
    "mod-6": {
        "name": "Workflow Champion",
        "description": "Understand issue life-cycle management.",
        "lessons": [
            "contribution-lifecycle",
        ],
    },
    "mod-7": {
        "name": "Rebase Sensei",
        "description": "Rebase, resolve conflicts, and parse CI/CD checks.",
        "lessons": [
            "rebasing-and-squashing",
            "conflict-resolution",
            "code-reviews-and-cicd",
        ],
    },
    "mod-8": {
        "name": "Hacktoberfest Ready",
        "description": "Find beginner-friendly repositories and issues.",
        "lessons": [
            "finding-projects",
        ],
    },
    "grad": {
        "name": "Atelier Graduate",
        "description": "Complete 100% of the learning program.",
        "lessons": [
            "what-is-open-source",
            "why-open-source-matters",
            "history-of-open-source",
            "benefits-of-contributing",
            "common-misconceptions",
            "repositories-and-commits",
            "branches",
            "merging",
            "remotes",
            "git-workflow",
            "github-repositories",
            "forks",
            "pull-requests",
            "issues",
            "discussions",
            "organizations",
            "respect-and-communication",
            "read-readme-and-contributing",
            "professional-prs-and-issues",
            "maintainer-review-processes",
            "first-contribution-walkthrough",
            "contribution-lifecycle",
            "rebasing-and-squashing",
            "conflict-resolution",
            "code-reviews-and-cicd",
            "finding-projects",
        ],
    },
    "first-pr": {
        "name": "First PR",
        "description": "Merged your first Pull Request.",
        "min_prs": 1,
    },
    "streak-7": {
        "name": "7 Day Streak",
        "description": "Contributed for 7 days.",
        "min_streak": 7,
    },
}


class BadgeEvaluator:
    @classmethod
    def evaluate(cls, user):
        if not user or not user.is_authenticated:
            return

        # Fetch user's completed lesson slugs
        completed_slugs = set(
            LessonProgress.objects.filter(user=user, completed=True).values_list(
                "lesson__slug", flat=True
            )
        )

        # Calculate PRs
        prs_merged = PullRequest.objects.filter(
            user=user, status=PullRequest.Status.MERGED
        ).count()

        # Calculate longest consecutive daily streak based on deterministic activity ledger
        from apps.progress.models import DailyActivity

        dates = sorted(
            list(
                DailyActivity.objects.filter(user=user)
                .values_list("date", flat=True)
                .distinct()
            )
        )
        longest_streak = 0
        current_streak = 0
        prev_date = None
        for date in dates:
            if prev_date is None:
                current_streak = 1
            elif (date - prev_date).days == 1:
                current_streak += 1
            elif (date - prev_date).days > 1:
                longest_streak = max(longest_streak, current_streak)
                current_streak = 1
            prev_date = date
        longest_streak = max(longest_streak, current_streak)
        streak_days = longest_streak

        # Fetch user's already earned badge slugs

        earned_slugs = set(
            UserBadge.objects.filter(user=user).values_list("badge__slug", flat=True)
        )

        for badge_slug, rule in BADGE_RULES.items():

            if badge_slug in earned_slugs:

                continue

            # Evaluate the rule
            meets_criteria = False
            if "min_lessons" in rule:

                min_lessons = rule["min_lessons"]
                if isinstance(min_lessons, int):
                    meets_criteria = len(completed_slugs) >= min_lessons
            elif "lessons" in rule:
                lessons_list = rule["lessons"]
                if isinstance(lessons_list, list):
                    meets_criteria = all(
                        slug in completed_slugs for slug in lessons_list
                    )
            elif "min_prs" in rule:
                meets_criteria = prs_merged >= rule["min_prs"]
            elif "min_streak" in rule:
                meets_criteria = streak_days >= rule["min_streak"]

            if meets_criteria:
                badge, _ = Badge.objects.get_or_create(
                    slug=badge_slug,
                    defaults={"name": rule["name"], "description": rule["description"]},
                )

                # Guard against concurrent evaluation race conditions
                try:
                    with transaction.atomic():
                        # The UserBadge post-save handler mints its artifact here.
                        UserBadge.objects.get_or_create(user=user, badge=badge)
                except IntegrityError:
                    # Race condition caught and handled gracefully; badge was already awarded
                    pass
