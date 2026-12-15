import logging

from django.apps import AppConfig

logger = logging.getLogger(__name__)


class UploadsConfig(AppConfig):
    name = "apps.uploads"

    def ready(self):
        from django.db.models.signals import post_migrate

        post_migrate.connect(self.register_schedules, sender=self)

    def register_schedules(self, sender=None, **kwargs):
        """Django-Q schedule that expires abandoned resumable uploads (issue #3749)."""
        try:
            from django_q.models import Schedule

            Schedule.objects.get_or_create(  # pyright: ignore[reportAttributeAccessIssue]
                name="expire-resumable-uploads",
                defaults={
                    "func": "apps.uploads.tasks.expire_resumable_uploads",
                    "schedule_type": Schedule.MINUTES,
                    "minutes": 15,
                    "repeats": -1,
                },
            )
        except Exception as exc:  # table not migrated yet or django_q not installed
            logger.warning("Could not register the upload expiry schedule: %s", exc)
