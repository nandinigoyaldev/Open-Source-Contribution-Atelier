from django.db import migrations


def drop_leaderboard_database_objects(apps, schema_editor):
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        if connection.vendor == "sqlite":
            cursor.execute("DROP VIEW IF EXISTS progress_leaderboard_mv")
            return

        if connection.vendor == "postgresql":
            cursor.execute(
                "SELECT relkind FROM pg_class "
                "WHERE oid = to_regclass('progress_leaderboard_mv')"
            )
            result = cursor.fetchone()
            if result:
                object_type = {
                    "m": "MATERIALIZED VIEW",
                    "v": "VIEW",
                }.get(result[0])
                if object_type:
                    cursor.execute(
                        f"DROP {object_type} IF EXISTS progress_leaderboard_mv"
                    )

            cursor.execute(
                "DROP TRIGGER IF EXISTS xp_event_leaderboard_trigger "
                "ON progress_xpevent"
            )
            cursor.execute("DROP FUNCTION IF EXISTS refresh_leaderboard_trigger_func()")


class Migration(migrations.Migration):
    dependencies = [
        ("progress", "0041_progress_query_indexes"),
    ]

    operations = [
        migrations.RunPython(drop_leaderboard_database_objects),
        migrations.DeleteModel(name="LeaderboardRank"),
        migrations.DeleteModel(name="LeaderboardArchive"),
    ]
