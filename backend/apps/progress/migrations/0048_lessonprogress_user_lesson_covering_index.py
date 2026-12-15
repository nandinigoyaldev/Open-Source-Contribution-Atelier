from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("progress", "0047_merge_20261205_0208"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="lessonprogress",
            index=models.Index(
                fields=["user", "lesson"],
                include=["completed", "score", "updated_at"],
                name="idx_progress_user_lesson_cover",
            ),
        ),
    ]
