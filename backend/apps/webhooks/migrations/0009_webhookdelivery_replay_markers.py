import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("webhooks", "0008_inboundwebhookevent"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="webhookdelivery",
            name="replay_count",
            field=models.PositiveIntegerField(
                default=0,  # pyright: ignore[reportArgumentType]
                help_text=(
                    "How many times this delivery has been replayed by hand. "
                    "Anything above zero is sent with the X-Webhook-Replay header."
                ),
            ),
        ),
        migrations.AddField(
            model_name="webhookdelivery",
            name="last_replayed_at",
            field=models.DateTimeField(
                blank=True,
                help_text="When this delivery was last replayed.",
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="webhookdelivery",
            name="last_replayed_by",
            field=models.ForeignKey(
                blank=True,
                help_text="Who last replayed this delivery.",
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
    ]
