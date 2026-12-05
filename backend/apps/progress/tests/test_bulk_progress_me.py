"""Tests for POST /api/progress/me/bulk/ (issue #3748)."""

from datetime import datetime, timezone
from typing import Any
from unittest.mock import patch

import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.content.models import Lesson
from apps.content.models import Organization as ContentOrganization
from apps.progress.constants import MAX_BULK_PROGRESS_BATCH_SIZE
from apps.progress.models import (
    DailyActivity,
    LessonProgress,
    LessonProgressSync,
    XPEvent,
)
from apps.progress.services.progress_versioning import VERSION_CONFLICT_CODE

XP: Any = XPEvent._default_manager
Activities: Any = DailyActivity._default_manager

URL = "/api/progress/me/bulk/"


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()
    yield
    cache.clear()


def _lesson(slug, organization=None):
    return Lesson.objects.create(
        slug=slug,
        title=slug,
        summary="fixture",
        content="fixture",
        difficulty="beginner",
        organization=organization,
    )


@pytest.fixture
def public_lessons(db):
    return [
        _lesson("lesson-one"),
        _lesson("lesson-two"),
        _lesson("lesson-three"),
    ]


@pytest.fixture
def org_a_lesson(db):
    return _lesson(
        "org-a-private",
        ContentOrganization._default_manager.create(name="Org A", slug="org-a"),
    )


@pytest.fixture
def org_b_lesson(db):
    return _lesson(
        "org-b-private",
        ContentOrganization._default_manager.create(name="Org B", slug="org-b"),
    )


@pytest.mark.django_db
class TestBulkProgressMeAuthAndBounds:
    def test_unauthenticated_returns_401(self, api_client):
        response = api_client.post(
            reverse("my-progress-bulk"),
            {"items": [{"lesson_slug": "lesson-one"}]},
            format="json",
        )
        assert response.status_code == 401

    def test_rejects_empty_batch(self, authed_client_a):
        response = authed_client_a.post(URL, {"items": []}, format="json")
        assert response.status_code == 400

    def test_rejects_batch_exceeding_max_size(self, authed_client_a):
        items = [
            {"lesson_slug": f"lesson-{i}", "score": 100, "completed": True}
            for i in range(MAX_BULK_PROGRESS_BATCH_SIZE + 1)
        ]
        response = authed_client_a.post(URL, {"items": items}, format="json")
        assert response.status_code == 400

    def test_accepts_max_boundary_batch(self, authed_client_a, user_a):
        lessons = [_lesson(f"bound-{i}") for i in range(MAX_BULK_PROGRESS_BATCH_SIZE)]
        items = [
            {"lesson_slug": lesson.slug, "score": 50, "completed": True}
            for lesson in lessons
        ]
        response = authed_client_a.post(URL, {"items": items}, format="json")
        assert response.status_code == 200
        assert response.data["summary"]["total"] == MAX_BULK_PROGRESS_BATCH_SIZE
        assert response.data["summary"]["created"] == MAX_BULK_PROGRESS_BATCH_SIZE
        assert (
            LessonProgress.objects.filter(user=user_a).count()
            == MAX_BULK_PROGRESS_BATCH_SIZE
        )


@pytest.mark.django_db
class TestBulkProgressMeOwnershipAndAccess:
    def test_rejects_other_org_lesson_without_aborting_valid_items(
        self, authed_client_a, user_a, org_a, public_lessons, org_a_lesson, org_b_lesson
    ):
        response = authed_client_a.post(
            URL,
            {
                "items": [
                    {
                        "lesson_slug": public_lessons[0].slug,
                        "score": 80,
                        "completed": True,
                    },
                    {
                        "lesson_slug": org_b_lesson.slug,
                        "score": 100,
                        "completed": True,
                    },
                    {
                        "lesson_slug": org_a_lesson.slug,
                        "score": 90,
                        "completed": True,
                    },
                ]
            },
            format="json",
        )

        assert response.status_code == 200
        results = response.data["results"]
        assert [r["status"] for r in results] == ["created", "error", "created"]
        assert results[0]["ok"] is True
        assert results[1]["ok"] is False
        assert results[1]["http_status"] == 403
        assert results[1]["code"] == "lesson_not_accessible"
        assert results[2]["ok"] is True

        assert LessonProgress.objects.filter(
            user=user_a, lesson=public_lessons[0]
        ).exists()
        assert LessonProgress.objects.filter(user=user_a, lesson=org_a_lesson).exists()
        assert not LessonProgress.objects.filter(
            user=user_a, lesson=org_b_lesson
        ).exists()
        assert response.data["summary"] == {
            "total": 3,
            "succeeded": 2,
            "created": 2,
            "updated": 0,
            "duplicate": 0,
            "failed": 1,
            "conflicts": 0,
        }

    def test_user_without_org_cannot_access_org_lesson(
        self, api_client, django_user_model, public_lessons, org_a_lesson
    ):
        solo = django_user_model.objects.create_user(
            username="solo-learner", email="solo@example.com", password="pw123456"
        )
        api_client.force_authenticate(user=solo)

        response = api_client.post(
            URL,
            {
                "items": [
                    {"lesson_slug": org_a_lesson.slug, "score": 100, "completed": True},
                    {
                        "lesson_slug": public_lessons[0].slug,
                        "score": 70,
                        "completed": True,
                    },
                ]
            },
            format="json",
        )

        assert response.status_code == 200
        assert response.data["results"][0]["code"] == "lesson_not_accessible"
        assert response.data["results"][0]["http_status"] == 403
        assert response.data["results"][1]["status"] == "created"
        assert not LessonProgress.objects.filter(
            user=solo, lesson=org_a_lesson
        ).exists()
        assert LessonProgress.objects.filter(
            user=solo, lesson=public_lessons[0]
        ).exists()

    def test_rejects_item_targeting_different_user_id(
        self, authed_client_a, user_a, user_b, public_lessons
    ):
        response = authed_client_a.post(
            URL,
            {
                "items": [
                    {
                        "user_id": user_b.id,
                        "lesson_slug": public_lessons[0].slug,
                        "score": 100,
                        "completed": True,
                    },
                    {
                        "user": user_a.id,
                        "lesson_slug": public_lessons[1].slug,
                        "score": 60,
                        "completed": False,
                    },
                ]
            },
            format="json",
        )

        assert response.status_code == 200
        results = response.data["results"]
        assert results[0]["ok"] is False
        assert results[0]["http_status"] == 403
        assert results[0]["code"] == "ownership_error"
        assert results[1]["ok"] is True
        assert results[1]["status"] == "created"

        assert not LessonProgress.objects.filter(user=user_b).exists()
        assert LessonProgress.objects.filter(
            user=user_a, lesson=public_lessons[1]
        ).exists()


@pytest.mark.django_db
class TestBulkProgressMePartialFailuresAndTransactions:
    def test_partial_failures_preserve_valid_upserts(
        self, authed_client_a, user_a, public_lessons, org_b_lesson
    ):
        LessonProgress.objects.create(
            user=user_a,
            lesson=public_lessons[1],
            completed=True,
            base_score=90,
            score=90,
            version=3,
        )

        response = authed_client_a.post(
            URL,
            {
                "items": [
                    # 0: valid create
                    {
                        "lesson_slug": public_lessons[0].slug,
                        "score": 85,
                        "completed": True,
                    },
                    # 1: missing lesson
                    {
                        "lesson_slug": "does-not-exist",
                        "score": 100,
                        "completed": True,
                    },
                    # 2: invalid item payload (negative score)
                    {
                        "lesson_slug": public_lessons[2].slug,
                        "score": -10,
                        "completed": True,
                    },
                    # 3: version conflict
                    {
                        "lesson_slug": public_lessons[1].slug,
                        "score": 20,
                        "completed": False,
                        "expected_version": 1,
                    },
                    # 4: inaccessible org lesson
                    {
                        "lesson_slug": org_b_lesson.slug,
                        "score": 100,
                        "completed": True,
                    },
                    # 5: valid create
                    {
                        "lesson_slug": public_lessons[2].slug,
                        "score": 75,
                        "completed": True,
                    },
                    # 6: non-dict item
                    "bad-item",
                ]
            },
            format="json",
        )

        assert response.status_code == 200
        results = response.data["results"]
        assert [r["index"] for r in results] == [0, 1, 2, 3, 4, 5, 6]
        assert results[0]["status"] == "created"
        assert results[0]["progress"]["score"] == 85

        assert results[1]["status"] == "error"
        assert results[1]["http_status"] == 404
        assert results[1]["code"] == "lesson_not_found"

        assert results[2]["status"] == "error"
        assert results[2]["http_status"] == 400
        assert results[2]["code"] == "validation_error"

        assert results[3]["status"] == "conflict"
        assert results[3]["http_status"] == 409
        assert results[3]["code"] == VERSION_CONFLICT_CODE
        assert results[3]["current"]["version"] == 3

        assert results[4]["status"] == "error"
        assert results[4]["http_status"] == 403
        assert results[4]["code"] == "lesson_not_accessible"

        assert results[5]["status"] == "created"
        assert results[5]["progress"]["score"] == 75

        assert results[6]["status"] == "error"
        assert results[6]["http_status"] == 400
        assert results[6]["code"] == "validation_error"

        assert response.data["summary"] == {
            "total": 7,
            "succeeded": 2,
            "created": 2,
            "updated": 0,
            "duplicate": 0,
            "failed": 5,
            "conflicts": 1,
        }

        assert (
            LessonProgress.objects.get(user=user_a, lesson=public_lessons[0]).score
            == 85
        )
        assert (
            LessonProgress.objects.get(user=user_a, lesson=public_lessons[2]).score
            == 75
        )
        assert (
            LessonProgress.objects.get(user=user_a, lesson=public_lessons[1]).version
            == 3
        )

    def test_single_transaction_rolls_back_on_unexpected_write_error(
        self, authed_client_a, user_a, public_lessons
    ):
        with patch(
            "apps.progress.services.progress_bulk_upsert_service.XPEvent.objects.bulk_create",
            side_effect=RuntimeError("db failure"),
        ):
            response = authed_client_a.post(
                URL,
                {
                    "items": [
                        {
                            "lesson_slug": public_lessons[0].slug,
                            "score": 80,
                            "completed": True,
                        },
                        {
                            "lesson_slug": public_lessons[1].slug,
                            "score": 90,
                            "completed": True,
                        },
                    ]
                },
                format="json",
            )

        assert response.status_code == 500
        assert not LessonProgress.objects.filter(user=user_a).exists()
        assert not XP.filter(user=user_a).exists()
        assert not Activities.filter(user=user_a).exists()


@pytest.mark.django_db
class TestBulkProgressMeDuplicateReplays:
    def test_item_idempotency_key_replay_is_deduplicated_across_batches(
        self, authed_client_a, user_a, public_lessons
    ):
        first = authed_client_a.post(
            URL,
            {
                "items": [
                    {
                        "lesson_slug": public_lessons[0].slug,
                        "score": 80,
                        "completed": True,
                        "idempotency_key": "sync-key-1",
                    }
                ]
            },
            format="json",
        )
        assert first.status_code == 200
        assert first.data["results"][0]["status"] == "created"
        assert first.data["results"][0]["progress"]["version"] == 1

        # Replay item 1 alongside a brand new item 2
        replay = authed_client_a.post(
            URL,
            {
                "items": [
                    {
                        "lesson_slug": public_lessons[0].slug,
                        "score": 80,
                        "completed": True,
                        "idempotency_key": "sync-key-1",
                    },
                    {
                        "lesson_slug": public_lessons[1].slug,
                        "score": 95,
                        "completed": True,
                        "idempotency_key": "sync-key-2",
                    },
                ]
            },
            format="json",
        )
        assert replay.status_code == 200
        assert replay.data["results"][0]["status"] == "duplicate"
        assert replay.data["results"][0]["ok"] is True
        assert replay.data["results"][0]["idempotency_replay"] is True
        assert replay.data["results"][0]["progress"]["version"] == 1
        assert replay.data["results"][1]["status"] == "created"
        assert replay.data["summary"]["duplicate"] == 1
        assert replay.data["summary"]["created"] == 1

        # No duplicate XP was awarded for lesson-one
        assert (
            XP.filter(
                user=user_a, source_type="lesson", source_id=public_lessons[0].id
            ).count()
            == 1
        )

    def test_duplicate_idempotency_key_within_same_batch(
        self, authed_client_a, user_a, public_lessons
    ):
        response = authed_client_a.post(
            URL,
            {
                "items": [
                    {
                        "lesson_slug": public_lessons[0].slug,
                        "score": 70,
                        "completed": True,
                        "idempotency_key": "same-batch-key",
                    },
                    {
                        "lesson_slug": public_lessons[0].slug,
                        "score": 70,
                        "completed": True,
                        "idempotency_key": "same-batch-key",
                    },
                ]
            },
            format="json",
        )

        assert response.status_code == 200
        assert [r["status"] for r in response.data["results"]] == [
            "created",
            "duplicate",
        ]
        assert response.data["results"][1]["idempotency_replay"] is True
        assert LessonProgress.objects.filter(user=user_a).count() == 1
        assert XP.filter(user=user_a).count() == 1
        assert LessonProgressSync.objects.filter(user=user_a).count() == 1

    def test_conflict_does_not_spend_item_idempotency_key(
        self, authed_client_a, user_a, public_lessons
    ):
        LessonProgress.objects.create(
            user=user_a,
            lesson=public_lessons[0],
            completed=True,
            base_score=50,
            score=50,
            version=2,
        )

        conflicted = authed_client_a.post(
            URL,
            {
                "items": [
                    {
                        "lesson_slug": public_lessons[0].slug,
                        "score": 100,
                        "completed": True,
                        "expected_version": 1,
                        "idempotency_key": "retryable-key",
                    }
                ]
            },
            format="json",
        )
        assert conflicted.data["results"][0]["status"] == "conflict"
        assert not LessonProgressSync.objects.filter(
            user=user_a, idempotency_key="retryable-key"
        ).exists()

        retried = authed_client_a.post(
            URL,
            {
                "items": [
                    {
                        "lesson_slug": public_lessons[0].slug,
                        "score": 100,
                        "completed": True,
                        "expected_version": 2,
                        "idempotency_key": "retryable-key",
                    }
                ]
            },
            format="json",
        )
        assert retried.data["results"][0]["status"] == "updated"
        assert retried.data["results"][0]["progress"]["version"] == 3
        assert retried.data["results"][0]["progress"]["score"] == 100

    def test_request_level_idempotency_header_replay_and_mismatch(
        self, authed_client_a, user_a, public_lessons
    ):
        body = {
            "items": [
                {
                    "lesson_slug": public_lessons[0].slug,
                    "score": 100,
                    "completed": True,
                }
            ]
        }
        first = authed_client_a.post(
            URL, body, format="json", HTTP_IDEMPOTENCY_KEY="batch-req-1"
        )
        assert first.status_code == 200
        assert first.data["results"][0]["status"] == "created"

        replay = authed_client_a.post(
            URL, body, format="json", HTTP_IDEMPOTENCY_KEY="batch-req-1"
        )
        assert replay.status_code == 200
        assert replay.headers.get("Idempotency-Replay") == "true"
        assert replay.data == first.data

        mismatch = authed_client_a.post(
            URL,
            {
                "items": [
                    {
                        "lesson_slug": public_lessons[1].slug,
                        "score": 50,
                        "completed": True,
                    }
                ]
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY="batch-req-1",
        )
        assert mismatch.status_code == 409

    def test_updates_same_lesson_sequentially_in_one_batch(
        self, authed_client_a, user_a, public_lessons, monkeypatch
    ):
        now = datetime(2026, 8, 20, 10, 0, tzinfo=timezone.utc)
        monkeypatch.setattr("django.utils.timezone.now", lambda: now)

        response = authed_client_a.post(
            URL,
            {
                "items": [
                    {
                        "lesson_slug": public_lessons[0].slug,
                        "score": 40,
                        "completed": False,
                    },
                    {
                        "lesson_slug": public_lessons[0].slug,
                        "score": 100,
                        "completed": True,
                    },
                ]
            },
            format="json",
        )

        assert response.status_code == 200
        assert [r["status"] for r in response.data["results"]] == [
            "created",
            "updated",
        ]
        prog = LessonProgress.objects.get(user=user_a, lesson=public_lessons[0])
        assert prog.completed is True
        assert prog.score == 100
        assert prog.version == 2
        assert Activities.filter(user=user_a).count() == 1
