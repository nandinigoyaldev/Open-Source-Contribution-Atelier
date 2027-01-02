from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("webhooks", "0008_envelope_encrypt_secrets"),
        ("webhooks", "0009_webhookdelivery_replay_markers"),
    ]

    operations = []
