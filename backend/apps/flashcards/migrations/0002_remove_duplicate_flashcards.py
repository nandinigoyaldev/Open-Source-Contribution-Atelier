"""Remove exact duplicate flashcards before the uniqueness constraint is added.

Importing the same deck twice used to create a second copy of every card. For
each group of cards in one deck with identical front and back text, this keeps
the oldest card (lowest id) and deletes the others together with their review
schedules and logs. The kept card keeps its own schedule and history.

The constraint is added in the next migration. It is a separate migration
because PostgreSQL cannot alter a table in the same transaction that deleted
rows with pending foreign-key checks.
"""

import hashlib

from django.db import migrations

BATCH_SIZE = 500


def _digest(text):
    return hashlib.md5((text or "").encode("utf-8"), usedforsecurity=False).digest()


def remove_duplicate_flashcards(apps, schema_editor):
    Deck = apps.get_model("flashcards", "Deck")
    Flashcard = apps.get_model("flashcards", "Flashcard")

    seen = set()
    duplicate_ids = []
    affected_decks = set()

    cards = (
        Flashcard.objects.order_by("id")
        .values_list("id", "deck_id", "front", "back")
        .iterator()
    )
    for card_id, deck_id, front, back in cards:
        key = (deck_id, _digest(front), _digest(back))
        if key in seen:
            duplicate_ids.append(card_id)
            affected_decks.add(deck_id)
        else:
            seen.add(key)

    for start in range(0, len(duplicate_ids), BATCH_SIZE):
        batch = duplicate_ids[start : start + BATCH_SIZE]
        Flashcard.objects.filter(pk__in=batch).delete()

    # Deck.card_count is stored, so refresh it for every deck that lost cards.
    for deck_id in affected_decks:
        Deck.objects.filter(pk=deck_id).update(
            card_count=Flashcard.objects.filter(deck_id=deck_id).count()
        )


class Migration(migrations.Migration):
    dependencies = [
        ("flashcards", "0001_initial"),
    ]

    operations = [
        # Deleted duplicates cannot be restored, so going back only reverses
        # the schema change in the next migration.
        migrations.RunPython(remove_duplicate_flashcards, migrations.RunPython.noop),
    ]
