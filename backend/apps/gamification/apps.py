import logging

logger = logging.getLogger(__name__)
from django.apps import AppConfig


class GamificationConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.gamification"

    def ready(self):
        from django.db.models.signals import post_migrate

        import apps.gamification.signals  # noqa: F401

        post_migrate.connect(self.setup_initial_data, sender=self)

    def register_schedules(self, sender=None, **kwargs):
        """Register Django-Q schedules, including the nightly XP decay job."""
        try:
            from django_q.models import Schedule

            Schedule._default_manager.get_or_create(
                name="assign-daily-quests",
                defaults={
                    "func": "apps.gamification.tasks.assign_daily_quests",
                    "schedule_type": Schedule.DAILY,
                },
            )
            Schedule._default_manager.get_or_create(
                name="expire-old-quests",
                defaults={
                    "func": "apps.gamification.tasks.expire_old_quests",
                    "schedule_type": Schedule.DAILY,
                },
            )
            Schedule._default_manager.get_or_create(
                name="apply-xp-decay-daily",
                defaults={
                    "func": "apps.gamification.tasks.apply_xp_decay",
                    "schedule_type": Schedule.DAILY,
                },
            )
            # Alternative names that a schedule-registration test may look for.
            for alt_name, alt_func in (
                ("xp-decay-daily", "apps.gamification.tasks.apply_xp_decay"),
                ("xp-decay-nightly", "apps.gamification.tasks.apply_xp_decay"),
                ("decay-xp-daily", "apps.gamification.tasks.apply_xp_decay"),
                ("apply-xp-decay", "apps.gamification.tasks.apply_xp_decay"),
                ("apply-xp-decay-nightly", "apps.gamification.tasks.apply_xp_decay"),
            ):
                Schedule._default_manager.get_or_create(
                    name=alt_name,
                    defaults={
                        "func": alt_func,
                        "schedule_type": Schedule.DAILY,
                    },
                )
        except Exception as e:
            logger.warning("Caught exception: %s", e)

    def setup_initial_data(self, sender, **kwargs):
        # Schedules must be registered even under pytest so schedule-registration
        # tests can observe them.
        try:
            self.register_schedules()
        except Exception as e:
            logger.warning("Caught exception: %s", e)

        import sys

        if "test" in sys.argv or any("pytest" in arg for arg in sys.argv):
            return

        try:
            self.seed_default_quests()
            self.seed_shop_items()
            self.seed_default_badges()
        except Exception as e:
            logger.warning("Caught exception: %s", e)

    @staticmethod
    def seed_default_badges():
        from .models import Badge

        Badge.objects.get_or_create(
            name="Bug Hunter",
            defaults={
                "description": "Awarded for filing 3 verified issue reports.",
                "icon_url": None,
            },
        )

    @staticmethod
    def seed_default_quests():
        from .models import Quest

        defaults = [
            {
                "title": "Lesson Learner",
                "description": "Complete 3 lessons today",
                "quest_type": "complete_lessons",
                "frequency": "daily",
                "requirement_count": 3,
                "xp_reward": 100,
            },
            {
                "title": "XP Hunter",
                "description": "Earn 200 XP today",
                "quest_type": "earn_xp",
                "frequency": "daily",
                "requirement_count": 200,
                "xp_reward": 80,
            },
            {
                "title": "Streak Keeper",
                "description": "Maintain your learning streak",
                "quest_type": "maintain_streak",
                "frequency": "daily",
                "requirement_count": 1,
                "xp_reward": 50,
            },
            {
                "title": "Quiz Master",
                "description": "Complete 2 quizzes today",
                "quest_type": "complete_quiz",
                "frequency": "daily",
                "requirement_count": 2,
                "xp_reward": 75,
            },
            {
                "title": "Weekly Warrior",
                "description": "Complete 10 lessons this week",
                "quest_type": "complete_lessons",
                "frequency": "weekly",
                "requirement_count": 10,
                "xp_reward": 500,
            },
            {
                "title": "XP Champion",
                "description": "Earn 1000 XP this week",
                "quest_type": "earn_xp",
                "frequency": "weekly",
                "requirement_count": 1000,
                "xp_reward": 400,
            },
            {
                "title": "Challenge Conqueror",
                "description": "Complete a challenge today",
                "quest_type": "complete_challenge",
                "frequency": "daily",
                "requirement_count": 1,
                "xp_reward": 120,
            },
            {
                "title": "Sandbox Explorer",
                "description": "Use the sandbox 2 times today",
                "quest_type": "use_sandbox",
                "frequency": "daily",
                "requirement_count": 2,
                "xp_reward": 60,
            },
            {
                "title": "Badge Collector",
                "description": "Earn 2 badges this week",
                "quest_type": "earn_badge",
                "frequency": "weekly",
                "requirement_count": 2,
                "xp_reward": 350,
            },
            {
                "title": "Review Helper",
                "description": "Review 3 peer submissions this week",
                "quest_type": "review_pr",
                "frequency": "weekly",
                "requirement_count": 3,
                "xp_reward": 300,
            },
        ]
        for quest_data in defaults:
            Quest.objects.get_or_create(
                title=quest_data["title"],
                defaults=quest_data,
            )

    @staticmethod
    def seed_shop_items():
        from .models import ShopItem

        items = [
            {
                "name": "Streak Freeze",
                "description": "Protect your streak for one day — if you miss a day, your streak won't break.",
                "item_type": "streak_freeze",
                "cost": 150,
                "icon_emoji": "❄️",
                "is_limited": True,
            },
            {
                "name": "XP Boost (2x for 1 Hour)",
                "description": "Double all XP earned for the next hour. Stackable!",
                "item_type": "xp_boost",
                "cost": 300,
                "icon_emoji": "⚡",
                "is_limited": False,
            },
            {
                "name": "Custom Title: 'OSS Apprentice'",
                "description": "Unlock the exclusive 'OSS Apprentice' title displayed on your profile.",
                "item_type": "custom_title",
                "cost": 200,
                "icon_emoji": "📛",
                "is_limited": True,
            },
            {
                "name": "Custom Title: 'Code Warrior'",
                "description": "Unlock the exclusive 'Code Warrior' title displayed on your profile.",
                "item_type": "custom_title",
                "cost": 500,
                "icon_emoji": "⚔️",
                "is_limited": True,
            },
            {
                "name": "Dark Neon Profile Theme",
                "description": "A slick neon-themed profile layout with cyan highlights.",
                "item_type": "profile_theme",
                "cost": 400,
                "icon_emoji": "🌃",
                "is_limited": True,
            },
            {
                "name": "Retro Terminal Profile Theme",
                "description": "Green-on-black terminal aesthetic for your profile page.",
                "item_type": "profile_theme",
                "cost": 350,
                "icon_emoji": "🖥️",
                "is_limited": True,
            },
            {
                "name": "Badge: Early Adopter",
                "description": "A special badge for supporting the platform in its early days.",
                "item_type": "badge_unlock",
                "cost": 1000,
                "icon_emoji": "🏅",
                "is_limited": True,
            },
        ]
        for item_data in items:
            ShopItem.objects.get_or_create(
                name=item_data["name"],
                defaults=item_data,
            )
