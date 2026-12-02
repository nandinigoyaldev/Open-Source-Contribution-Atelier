import uuid

from django.core.management.base import BaseCommand

from apps.sandbox.models import ADROption, ADRScenario


class Command(BaseCommand):
    help = "Seeds initial ADR Scenarios."

    def handle(self, *args, **options):
        self.stdout.write("Seeding ADR Scenarios...")

        scenario, _ = ADRScenario.objects.update_or_create(
            title="Choosing a Caching Layer",
            defaults={
                "context": "The homepage repeatedly loads the same public activity summary, which changes infrequently. Choose a caching approach that reduces database work without serving stale data for too long.",
                "constraints": "The solution must support horizontal scaling, expiration and invalidation, and low-latency reads.",
            },
        )

        options = (
            {
                "title": "Use Memcached",
                "pros": "Fast, simple key-value storage with a multi-threaded server.",
                "cons": "Values are ephemeral, and the feature set is intentionally limited.",
                "is_optimal": False,
            },
            {
                "title": "Use Redis",
                "pros": "Supports key expiration, atomic operations, persistence, replication, and clustering.",
                "cons": "Requires memory capacity planning and additional infrastructure.",
                "is_optimal": True,
            },
            {
                "title": "Use Database Caching (PostgreSQL Materialized Views)",
                "pros": "No new infrastructure is needed, and data remains in the SQL ecosystem.",
                "cons": "Views need refreshing, and querying them still adds load to the primary database.",
                "is_optimal": False,
            },
        )
        for option_data in options:
            title = option_data["title"]
            defaults = {
                key: value for key, value in option_data.items() if key != "title"
            }
            existing = ADROption.objects.filter(scenario=scenario, title=title)
            if existing.exists():
                existing.update(**defaults)
            else:
                ADROption.objects.create(scenario=scenario, **option_data)

        self.stdout.write(self.style.SUCCESS("Successfully seeded ADR Scenarios."))
