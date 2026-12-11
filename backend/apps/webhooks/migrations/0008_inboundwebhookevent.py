# The InboundWebhookEvent model was merged without a migration, so the table was
# never created and every request that records an inbound event failed with
# "no such table". This is the migration `makemigrations webhooks` generates for
# the model as it is on main.

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("webhooks", "0007_webhookendpoint_circuit_breaker"),
    ]

    operations = [
        migrations.CreateModel(
            name="InboundWebhookEvent",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("provider", models.CharField(db_index=True, max_length=64)),
                ("event_id", models.CharField(db_index=True, max_length=255)),
                ("event_type", models.CharField(db_index=True, max_length=128)),
                (
                    "signature_valid",
                    models.BooleanField(
                        default=False  # pyright: ignore[reportArgumentType]
                    ),
                ),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("received", "Received"),
                            ("processed", "Processed"),
                            ("duplicate", "Duplicate"),
                            ("rejected", "Rejected"),
                            ("out_of_order", "Out of Order"),
                            ("failed", "Failed"),
                        ],
                        db_index=True,
                        default="received",
                        max_length=32,
                    ),
                ),
                ("payload", models.JSONField(blank=True, default=dict)),
                ("event_timestamp", models.DateTimeField(blank=True, null=True)),
                ("sequence", models.BigIntegerField(blank=True, null=True)),
                ("failure_reason", models.TextField(blank=True, default="")),
                (
                    "replayed",
                    models.BooleanField(
                        default=False  # pyright: ignore[reportArgumentType]
                    ),
                ),
                ("replayed_at", models.DateTimeField(blank=True, null=True)),
                (
                    "replayed_by",
                    models.CharField(blank=True, default="", max_length=150),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "ordering": ["-created_at"],
            },
        ),
        migrations.AddConstraint(
            model_name="inboundwebhookevent",
            constraint=models.UniqueConstraint(
                condition=models.Q(("event_id__gt", "")),
                fields=("provider", "event_id"),
                name="webhooks_unique_provider_event_id",
            ),
        ),
    ]
