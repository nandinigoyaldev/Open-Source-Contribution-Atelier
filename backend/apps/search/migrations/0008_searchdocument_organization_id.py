from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("search", "0007_searchindexfailure"),
    ]

    operations = [
        migrations.AddField(
            model_name="searchdocument",
            name="organization_id",
            field=models.PositiveIntegerField(blank=True, db_index=True, null=True),
        ),
        migrations.AddIndex(
            model_name="searchdocument",
            index=models.Index(
                fields=["content_type_name", "organization_id"],
                name="idx_searchdoc_type_org",
            ),
        ),
    ]
