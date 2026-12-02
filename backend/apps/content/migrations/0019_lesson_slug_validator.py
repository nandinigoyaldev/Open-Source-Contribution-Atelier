from django.db import migrations, models

import apps.content.validators


class Migration(migrations.Migration):
    """Adds the kebab-case validator to Lesson.slug (#3745). No SQL runs: validators only
    apply in forms, serializers and full_clean(), never in the database."""

    dependencies = [
        ("content", "0018_curriculum_release_manifest"),
    ]

    operations = [
        migrations.AlterField(
            model_name="lesson",
            name="slug",
            field=models.SlugField(
                unique=True,
                validators=[apps.content.validators.validate_lesson_slug],
            ),
        ),
    ]
