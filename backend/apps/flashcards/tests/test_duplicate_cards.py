# pyright: reportAttributeAccessIssue=false, reportGeneralTypeIssues=false
"""
Tests for the one-card-per-front/back-pair rule in a deck (#3746).
"""

import importlib
from types import SimpleNamespace
from unittest.mock import patch

from django.apps import apps as django_apps
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, connection, transaction
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from apps.flashcards.models import Deck, Flashcard, ReviewSchedule
from apps.flashcards.serializers import FlashcardSerializer
from apps.flashcards.services import create_deck_from_lesson, find_duplicate_cards
from apps.flashcards.views import _is_duplicate_card_error

CONSTRAINT_NAME = "uniq_fc_deck_front_back"


class DuplicateCardTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="ada", password="testpass123")
        self.other_user = User.objects.create_user(
            username="grace", password="testpass123"
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.deck = Deck.objects.create(user=self.user, title="Git")
        self.other_deck = Deck.objects.create(user=self.user, title="Python")

    def add_card(self, front="What is a commit?", back="A snapshot.", deck=None):
        return Flashcard.objects.create(deck=deck or self.deck, front=front, back=back)


class FlashcardConstraintTest(DuplicateCardTestCase):
    """The rule is enforced by the database, not only by the API."""

    def test_same_front_and_back_in_one_deck_is_rejected(self):
        self.add_card()

        with self.assertRaises(IntegrityError), transaction.atomic():
            self.add_card()

        self.assertEqual(Flashcard.objects.filter(deck=self.deck).count(), 1)

    def test_same_front_and_back_in_another_deck_is_allowed(self):
        self.add_card()
        self.add_card(deck=self.other_deck)

        self.assertEqual(Flashcard.objects.count(), 2)

    def test_same_front_with_a_different_back_is_allowed(self):
        self.add_card(back="A snapshot.")
        self.add_card(back="A saved change.")

        self.assertEqual(Flashcard.objects.filter(deck=self.deck).count(), 2)

    def test_same_back_with_a_different_front_is_allowed(self):
        self.add_card(front="What is a commit?")
        self.add_card(front="Define commit.")

        self.assertEqual(Flashcard.objects.filter(deck=self.deck).count(), 2)

    def test_only_exact_text_counts_as_a_duplicate(self):
        self.add_card(front="What is a commit?")
        self.add_card(front="what is a commit?")
        self.add_card(front="What is a commit? ")

        self.assertEqual(Flashcard.objects.filter(deck=self.deck).count(), 3)

    def test_very_long_cards_are_stored_and_still_checked(self):
        # A plain unique index on text this long would exceed PostgreSQL's
        # btree row size limit.
        front = "q" * 20_000
        back = "a" * 20_000
        self.add_card(front=front, back=back)

        with self.assertRaises(IntegrityError), transaction.atomic():
            self.add_card(front=front, back=back)

    def test_a_card_can_be_saved_again_without_changes(self):
        card = self.add_card()
        card.hint = "Think of git log."
        card.save()

        self.assertEqual(Flashcard.objects.filter(deck=self.deck).count(), 1)

    def test_full_clean_reports_the_duplicate_with_a_readable_message(self):
        self.add_card()
        duplicate = Flashcard(
            deck=self.deck, front="What is a commit?", back="A snapshot."
        )

        with self.assertRaises(DjangoValidationError) as raised:
            duplicate.validate_constraints()

        self.assertIn(
            "already has a card with the same front and back", str(raised.exception)
        )


class FlashcardCreateDuplicateApiTest(DuplicateCardTestCase):
    """POST and PATCH on a single card."""

    def create_url(self, deck=None):
        return reverse("flashcards:card-list", args=[(deck or self.deck).id])

    def test_creating_a_duplicate_returns_400_that_names_the_existing_card(self):
        existing = self.add_card()

        response = self.client.post(
            self.create_url(),
            {"front": existing.front, "back": existing.back},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        body = response.content.decode()
        self.assertIn("already has a card with the same front and back", body)
        self.assertIn(f"card id {existing.pk}", body)
        self.assertEqual(Flashcard.objects.filter(deck=self.deck).count(), 1)

    def test_a_rejected_duplicate_does_not_change_the_card_count_or_schedules(self):
        existing = self.add_card()
        self.deck.recalculate_card_count()

        self.client.post(
            self.create_url(),
            {"front": existing.front, "back": existing.back},
            format="json",
        )

        self.deck.refresh_from_db()
        self.assertEqual(self.deck.card_count, 1)
        self.assertEqual(ReviewSchedule.objects.count(), 0)

    def test_the_same_card_can_be_created_in_another_deck(self):
        existing = self.add_card()

        response = self.client.post(
            self.create_url(self.other_deck),
            {"front": existing.front, "back": existing.back},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_editing_a_card_into_a_duplicate_returns_400(self):
        first = self.add_card(front="Q1", back="A1")
        second = self.add_card(front="Q2", back="A2")

        response = self.client.patch(
            reverse("flashcards:card-detail", args=[second.id]),
            {"front": first.front, "back": first.back},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        second.refresh_from_db()
        self.assertEqual((second.front, second.back), ("Q2", "A2"))

    def test_editing_only_the_front_checks_it_against_the_stored_back(self):
        self.add_card(front="Q1", back="A1")
        second = self.add_card(front="Q2", back="A1")

        response = self.client.patch(
            reverse("flashcards:card-detail", args=[second.id]),
            {"front": "Q1"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_saving_a_card_with_its_own_text_is_not_a_duplicate(self):
        card = self.add_card(front="Q1", back="A1")

        response = self.client.patch(
            reverse("flashcards:card-detail", args=[card.id]),
            {"front": "Q1", "back": "A1", "hint": "A new hint"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        card.refresh_from_db()
        self.assertEqual(card.hint, "A new hint")

    def test_the_check_ignores_cards_in_decks_the_user_does_not_own(self):
        stranger_deck = Deck.objects.create(user=self.other_user, title="Private")
        Flashcard.objects.create(deck=stranger_deck, front="Q", back="A")
        serializer = FlashcardSerializer(
            data={"front": "Q", "back": "A"},
            context={
                "request": SimpleNamespace(user=self.user),
                "view": SimpleNamespace(kwargs={"deck_id": stranger_deck.id}),
            },
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)


class FlashcardBulkCreateDuplicateApiTest(DuplicateCardTestCase):
    """Importing a deck of cards, including importing it twice."""

    def bulk_url(self):
        return reverse("flashcards:card-bulk-create", args=[self.deck.id])

    cards = [
        {"front": "Q1", "back": "A1"},
        {"front": "Q2", "back": "A2"},
        {"front": "Q3", "back": "A3"},
    ]

    def test_importing_the_same_cards_twice_is_rejected_and_adds_nothing(self):
        first = self.client.post(self.bulk_url(), {"cards": self.cards}, format="json")
        self.assertEqual(first.status_code, status.HTTP_201_CREATED)

        second = self.client.post(self.bulk_url(), {"cards": self.cards}, format="json")

        self.assertEqual(second.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("3 of 3 cards", second.data["error"])
        self.assertIn("Nothing was added", second.data["error"])
        self.assertEqual(
            [(d["index"], d["reason"]) for d in second.data["duplicates"]],
            [(0, "already_in_deck"), (1, "already_in_deck"), (2, "already_in_deck")],
        )
        self.assertEqual(Flashcard.objects.filter(deck=self.deck).count(), 3)
        self.assertEqual(ReviewSchedule.objects.count(), 3)
        self.deck.refresh_from_db()
        self.assertEqual(self.deck.card_count, 3)

    def test_the_error_names_the_existing_card_and_the_front_text(self):
        existing = self.add_card(front="Q2", back="A2")

        response = self.client.post(
            self.bulk_url(), {"cards": self.cards}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data["duplicates"],
            [
                {
                    "index": 1,
                    "front": "Q2",
                    "reason": "already_in_deck",
                    "existing_id": existing.pk,
                }
            ],
        )

    def test_one_duplicate_rejects_the_whole_batch(self):
        self.add_card(front="Q2", back="A2")

        self.client.post(self.bulk_url(), {"cards": self.cards}, format="json")

        self.assertEqual(Flashcard.objects.filter(deck=self.deck).count(), 1)

    def test_a_card_repeated_inside_one_request_is_rejected(self):
        cards = [
            {"front": "Q1", "back": "A1"},
            {"front": "Q2", "back": "A2"},
            {"front": "Q1", "back": "A1"},
        ]

        response = self.client.post(self.bulk_url(), {"cards": cards}, format="json")

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data["duplicates"],
            [
                {
                    "index": 2,
                    "front": "Q1",
                    "reason": "repeated_in_request",
                    "duplicate_of": 0,
                }
            ],
        )
        self.assertEqual(Flashcard.objects.filter(deck=self.deck).count(), 0)

    def test_cards_with_the_same_front_and_different_backs_are_accepted(self):
        cards = [{"front": "Q1", "back": "A1"}, {"front": "Q1", "back": "A2"}]

        response = self.client.post(self.bulk_url(), {"cards": cards}, format="json")

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["created"], 2)

    def test_new_cards_can_be_added_after_an_earlier_import(self):
        self.client.post(self.bulk_url(), {"cards": self.cards}, format="json")

        response = self.client.post(
            self.bulk_url(), {"cards": [{"front": "Q4", "back": "A4"}]}, format="json"
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.deck.refresh_from_db()
        self.assertEqual(self.deck.card_count, 4)

    def test_the_same_cards_can_be_imported_into_another_deck(self):
        self.client.post(self.bulk_url(), {"cards": self.cards}, format="json")

        response = self.client.post(
            reverse("flashcards:card-bulk-create", args=[self.other_deck.id]),
            {"cards": self.cards},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_a_null_front_or_back_is_rejected_as_such_and_adds_nothing(self):
        for field, cards in (
            ("front", [{"front": None, "back": "A"}]),
            ("back", [{"front": "Q", "back": None}]),
        ):
            with self.subTest(field=field):
                response = self.client.post(
                    self.bulk_url(), {"cards": cards}, format="json"
                )

                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
                body = response.content.decode()
                self.assertIn(f"null '{field}'", body)
                self.assertNotIn("already has a card", body)
                self.assertEqual(Flashcard.objects.filter(deck=self.deck).count(), 0)

    def test_find_duplicate_cards_returns_nothing_for_new_cards(self):
        self.assertEqual(find_duplicate_cards(self.deck, self.cards), [])


class ConcurrentDuplicateTest(DuplicateCardTestCase):
    """Two requests can both pass the pre-check; the constraint then decides.

    These tests skip the pre-check so the database constraint is the only
    thing that rejects the card, the way it is when another request inserts
    the same card between the check and the insert.
    """

    def test_bulk_create_turns_a_constraint_error_into_a_400_and_adds_nothing(self):
        self.add_card(front="Q2", back="A2")
        cards = [
            {"front": "Q1", "back": "A1"},
            {"front": "Q2", "back": "A2"},
            {"front": "Q3", "back": "A3"},
        ]

        with patch("apps.flashcards.views.find_duplicate_cards", return_value=[]):
            response = self.client.post(
                reverse("flashcards:card-bulk-create", args=[self.deck.id]),
                {"cards": cards},
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("Nothing was added", response.data["error"])
        self.assertEqual(Flashcard.objects.filter(deck=self.deck).count(), 1)
        self.assertEqual(ReviewSchedule.objects.count(), 0)

    def test_creating_a_card_turns_a_constraint_error_into_a_400(self):
        existing = self.add_card()

        with patch.object(FlashcardSerializer, "validate", lambda self, attrs: attrs):
            response = self.client.post(
                reverse("flashcards:card-list", args=[self.deck.id]),
                {"front": existing.front, "back": existing.back},
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn(
            "already has a card with the same front and back",
            response.content.decode(),
        )
        self.assertEqual(Flashcard.objects.filter(deck=self.deck).count(), 1)

    def test_editing_a_card_turns_a_constraint_error_into_a_400(self):
        first = self.add_card(front="Q1", back="A1")
        second = self.add_card(front="Q2", back="A2")

        with patch.object(FlashcardSerializer, "validate", lambda self, attrs: attrs):
            response = self.client.patch(
                reverse("flashcards:card-detail", args=[second.id]),
                {"front": first.front, "back": first.back},
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        second.refresh_from_db()
        self.assertEqual((second.front, second.back), ("Q2", "A2"))

    def test_the_bulk_error_still_names_the_card_that_won_the_race(self):
        existing = self.add_card(front="Q2", back="A2")
        cards = [{"front": "Q1", "back": "A1"}, {"front": "Q2", "back": "A2"}]
        calls = []

        def pass_the_first_check_only(deck, cards_data):
            calls.append(1)
            return [] if len(calls) == 1 else find_duplicate_cards(deck, cards_data)

        with patch(
            "apps.flashcards.views.find_duplicate_cards",
            side_effect=pass_the_first_check_only,
        ):
            response = self.client.post(
                reverse("flashcards:card-bulk-create", args=[self.deck.id]),
                {"cards": cards},
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data["duplicates"],
            [
                {
                    "index": 1,
                    "front": "Q2",
                    "reason": "already_in_deck",
                    "existing_id": existing.id,
                }
            ],
        )
        self.assertEqual(Flashcard.objects.filter(deck=self.deck).count(), 1)

    def test_the_create_error_names_the_card_that_won_the_race(self):
        existing = self.add_card()

        with patch.object(FlashcardSerializer, "validate", lambda self, attrs: attrs):
            response = self.client.post(
                reverse("flashcards:card-list", args=[self.deck.id]),
                {"front": existing.front, "back": existing.back},
                format="json",
            )

        self.assertIn(f"(card id {existing.id})", response.content.decode())

    def test_the_edit_error_names_the_other_card_not_the_one_being_edited(self):
        first = self.add_card(front="Q1", back="A1")
        second = self.add_card(front="Q2", back="A2")

        with patch.object(FlashcardSerializer, "validate", lambda self, attrs: attrs):
            response = self.client.patch(
                reverse("flashcards:card-detail", args=[second.id]),
                {"front": first.front, "back": first.back},
                format="json",
            )

        self.assertIn(f"(card id {first.id})", response.content.decode())
        self.assertNotIn(f"(card id {second.id})", response.content.decode())

    def test_the_real_constraint_error_is_recognised_as_a_duplicate(self):
        self.add_card()

        with self.assertRaises(IntegrityError) as caught:
            with transaction.atomic():
                self.add_card()

        self.assertTrue(_is_duplicate_card_error(caught.exception))

    def test_other_integrity_errors_are_not_reported_as_duplicates(self):
        not_null = IntegrityError(
            "NOT NULL constraint failed: flashcards_flashcard.front"
        )
        self.assertFalse(_is_duplicate_card_error(not_null))

        card = self.add_card(front="Q1", back="A1")
        with patch.object(FlashcardSerializer, "save", side_effect=not_null):
            created = self.client.post(
                reverse("flashcards:card-list", args=[self.deck.id]),
                {"front": "Q2", "back": "A2"},
                format="json",
            )
            edited = self.client.patch(
                reverse("flashcards:card-detail", args=[card.id]),
                {"front": "Q3"},
                format="json",
            )
        with patch.object(Flashcard.objects, "bulk_create", side_effect=not_null):
            imported = self.client.post(
                reverse("flashcards:card-bulk-create", args=[self.deck.id]),
                {"cards": [{"front": "Q4", "back": "A4"}]},
                format="json",
            )

        for name, response in (
            ("create", created),
            ("edit", edited),
            ("bulk create", imported),
        ):
            with self.subTest(request=name):
                # An unexpected failure stays a server error; it is not
                # relabelled as a duplicate card.
                self.assertEqual(
                    response.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR
                )
                self.assertNotIn("already has a card", response.content.decode())


class LessonDeckDuplicateObjectivesTest(DuplicateCardTestCase):
    def test_a_repeated_learning_objective_makes_one_card(self):
        lesson = SimpleNamespace(
            title="Branching",
            learning_objectives=[
                "Create a branch",
                {"question": "What is HEAD?", "answer": "The current commit."},
                "Create a branch",
                {"question": "What is HEAD?", "answer": "The current commit."},
                {"question": "What is HEAD?", "answer": "A pointer."},
            ],
        )

        deck = create_deck_from_lesson(self.user, lesson)

        self.assertEqual(deck.cards.count(), 3)
        deck.refresh_from_db()
        self.assertEqual(deck.card_count, 3)
        self.assertEqual(ReviewSchedule.objects.filter(flashcard__deck=deck).count(), 3)


class RemoveDuplicateFlashcardsMigrationTest(TransactionTestCase):
    """The data migration that runs before the constraint is added."""

    def setUp(self):
        self.constraint = next(
            c for c in Flashcard._meta.constraints if c.name == CONSTRAINT_NAME
        )
        with connection.schema_editor() as editor:
            editor.remove_constraint(Flashcard, self.constraint)
        self.addCleanup(self.restore_constraint)

        self.user = User.objects.create_user(username="ada", password="testpass123")
        self.deck = Deck.objects.create(user=self.user, title="Git")
        self.other_deck = Deck.objects.create(user=self.user, title="Python")

    def restore_constraint(self):
        Flashcard.objects.all().delete()
        with connection.schema_editor() as editor:
            editor.add_constraint(Flashcard, self.constraint)

    def run_migration(self):
        module = importlib.import_module(
            "apps.flashcards.migrations.0002_remove_duplicate_flashcards"
        )
        module.remove_duplicate_flashcards(django_apps, None)

    def card(self, deck, front, back):
        card = Flashcard.objects.create(deck=deck, front=front, back=back)
        ReviewSchedule.objects.create(
            user=self.user, flashcard=card, next_review="2026-01-01T00:00:00Z"
        )
        return card

    def test_keeps_the_oldest_card_and_removes_its_copies(self):
        oldest = self.card(self.deck, "Q1", "A1")
        self.card(self.deck, "Q2", "A2")
        self.card(self.deck, "Q1", "A1")
        self.card(self.deck, "Q1", "A1")

        self.run_migration()

        remaining = list(Flashcard.objects.filter(deck=self.deck).order_by("id"))
        self.assertEqual(len(remaining), 2)
        self.assertEqual(remaining[0].pk, oldest.pk)

    def test_removes_the_review_schedules_of_deleted_copies_only(self):
        oldest = self.card(self.deck, "Q1", "A1")
        self.card(self.deck, "Q1", "A1")

        self.run_migration()

        self.assertEqual(ReviewSchedule.objects.count(), 1)
        self.assertEqual(ReviewSchedule.objects.get().flashcard_id, oldest.pk)

    def test_updates_the_stored_card_count_of_affected_decks(self):
        self.card(self.deck, "Q1", "A1")
        self.card(self.deck, "Q1", "A1")
        self.card(self.other_deck, "Q9", "A9")
        Deck.objects.filter(pk=self.deck.pk).update(card_count=2)
        Deck.objects.filter(pk=self.other_deck.pk).update(card_count=1)

        self.run_migration()

        self.deck.refresh_from_db()
        self.other_deck.refresh_from_db()
        self.assertEqual(self.deck.card_count, 1)
        self.assertEqual(self.other_deck.card_count, 1)

    def test_leaves_the_same_card_in_different_decks_alone(self):
        self.card(self.deck, "Q1", "A1")
        self.card(self.other_deck, "Q1", "A1")

        self.run_migration()

        self.assertEqual(Flashcard.objects.count(), 2)

    def test_leaves_near_duplicates_alone(self):
        self.card(self.deck, "Q1", "A1")
        self.card(self.deck, "Q1", "A1 ")
        self.card(self.deck, "q1", "A1")

        self.run_migration()

        self.assertEqual(Flashcard.objects.filter(deck=self.deck).count(), 3)

    def test_does_nothing_when_there_are_no_duplicates(self):
        self.card(self.deck, "Q1", "A1")
        self.card(self.deck, "Q2", "A2")

        self.run_migration()

        self.assertEqual(Flashcard.objects.count(), 2)
        self.assertEqual(ReviewSchedule.objects.count(), 2)

    def test_the_constraint_can_be_added_afterwards(self):
        self.card(self.deck, "Q1", "A1")
        self.card(self.deck, "Q1", "A1")
        self.run_migration()

        with connection.schema_editor() as editor:
            editor.add_constraint(Flashcard, self.constraint)
            editor.remove_constraint(Flashcard, self.constraint)
