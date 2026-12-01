from django.apps import AppConfig


class StudyGroupsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.study_groups"
    verbose_name = "Study Groups"

    def ready(self):
        from . import signals  # noqa: F401
