"""
List lesson rows whose slug is not lowercase kebab-case.

Model validation only runs for the admin and the API, so rows loaded from fixtures or
older data can still hold slugs like "Intro Git" that break lesson URLs. This command
finds them without changing anything.

Usage:
  python manage.py check_lesson_slugs
  python manage.py check_lesson_slugs --format json
  python manage.py check_lesson_slugs --fail-on-invalid
"""

import json

from django.core.management.base import BaseCommand, CommandError

from apps.content.models import Lesson
from apps.content.validators import slug_problems


class Command(BaseCommand):
    help = (
        "Report Lesson rows whose slug is not lowercase kebab-case "
        "(for example 'Intro Git' or '-intro')."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--format",
            choices=("text", "json"),
            default="text",
            help="Output format",
        )
        parser.add_argument(
            "--fail-on-invalid",
            action="store_true",
            help="Exit with code 1 when any slug is invalid",
        )

    def handle(self, *args, **options):
        lessons = list(Lesson.objects.order_by("id").values_list("id", "slug"))
        invalid = [
            {"id": lesson_id, "slug": slug, "problems": slug_problems(slug)}
            for lesson_id, slug in lessons
            if slug_problems(slug)
        ]

        if options["format"] == "json":
            self.stdout.write(
                json.dumps(
                    {
                        "checked": len(lessons),
                        "invalid": invalid,
                        "has_invalid": bool(invalid),
                    },
                    indent=2,
                )
            )
        elif not invalid:
            self.stdout.write(
                self.style.SUCCESS(f"All {len(lessons)} lesson slugs are valid.")
            )
        else:
            self.stdout.write(
                self.style.WARNING(
                    f"{len(invalid)} of {len(lessons)} lesson slugs are not "
                    "lowercase kebab-case:"
                )
            )
            for row in invalid:
                self.stdout.write(
                    f"  - id {row['id']}: {row['slug']!r} ({', '.join(row['problems'])})"
                )
            self.stdout.write(
                self.style.NOTICE(
                    "Hint: rename each slug in the admin, and update any links that use it."
                )
            )

        if invalid and options["fail_on_invalid"]:
            raise CommandError(f"{len(invalid)} lesson slug(s) are invalid.")
