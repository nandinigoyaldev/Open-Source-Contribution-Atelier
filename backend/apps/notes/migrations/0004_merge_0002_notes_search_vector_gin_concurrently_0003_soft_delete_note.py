from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("notes", "0002_notes_search_vector_gin_concurrently"),
        ("notes", "0003_soft_delete_note"),
    ]

    operations = []
