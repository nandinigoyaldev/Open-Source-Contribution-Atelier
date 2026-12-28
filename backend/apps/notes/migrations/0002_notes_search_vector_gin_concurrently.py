from django.db import migrations


class Migration(migrations.Migration):
    """Add generated tsvector column and non-blocking GIN index for notes FTS."""

    atomic = False  # Required for CREATE INDEX CONCURRENTLY in PostgreSQL

    dependencies = [
        ("notes", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(
            sql="""
                ALTER TABLE notes_note
                ADD COLUMN IF NOT EXISTS search_vector tsvector
                GENERATED ALWAYS AS (
                    setweight(to_tsvector(\x27english\x27, coalesce(title, \x27\x27)), \x27A\x27) ||
                    setweight(to_tsvector(\x27english\x27, coalesce(body, \x27\x27)), \x27B\x27)
                ) STORED;
            """,
            reverse_sql="""
                ALTER TABLE notes_note
                DROP COLUMN IF EXISTS search_vector;
            """,
        ),
        migrations.RunSQL(
            sql="""
                CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_notes_note_search_vector
                ON notes_note USING GIN (search_vector);
            """,
            reverse_sql="""
                DROP INDEX CONCURRENTLY IF EXISTS idx_notes_note_search_vector;
            """,
        ),
    ]
