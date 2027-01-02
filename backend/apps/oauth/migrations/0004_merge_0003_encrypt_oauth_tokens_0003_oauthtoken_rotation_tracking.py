from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("oauth", "0003_encrypt_oauth_tokens"),
        ("oauth", "0003_oauthtoken_rotation_tracking"),
    ]

    operations = []
