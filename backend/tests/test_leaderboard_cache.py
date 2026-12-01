from datetime import timedelta
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model

User = get_user_model()
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.content.models import Lesson
from apps.progress.models import LessonProgress

DASHBOARD_URL = "/api/leaderboard/"
HALL_OF_FAME_URL = "/api/progress/leaderboard/"


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.mark.django_db
class TestLeaderboardCaching:
    def test_returns_200(self, api_client):
        response = api_client.get("/api/leaderboard/")
        assert response.status_code == 200

    def test_caches_response_on_first_call(self, api_client):
        api_client.get("/api/leaderboard/")
        assert cache.get("leaderboard_page_all_20_1") is not None

    def test_second_call_uses_cache_not_db(self, api_client):
        api_client.get("/api/leaderboard/")

        with patch(
            "apps.dashboard.views.LeaderboardView.get_queryset"
        ) as mock_get_queryset:
            response = api_client.get("/api/leaderboard/")
            mock_get_queryset.assert_not_called()
        assert response.status_code == 200

    def test_different_pages_cached_separately(self, api_client):
        for i in range(25):
            User.objects.create_user(username=f"user{i}", password="pw12345!")

        api_client.get("/api/leaderboard/?page=1")
        api_client.get("/api/leaderboard/?page=2")

        assert cache.get("leaderboard_page_all_20_1") is not None
        assert cache.get("leaderboard_page_all_20_2") is not None
        assert cache.get("leaderboard_page_all_20_1") != cache.get(
            "leaderboard_page_all_20_2"
        )

    def test_cache_expires_after_ttl(self, api_client):
        with patch("apps.dashboard.views.cache.set") as mock_set:
            api_client.get("/api/leaderboard/")
            # Find the leaderboard cache call among throttle calls
            leaderboard_calls = [
                call
                for call in mock_set.call_args_list
                if call.args[0].startswith("leaderboard_page_")
            ]
            assert len(leaderboard_calls) == 1
            _, _, ttl = leaderboard_calls[0].args
            assert ttl == 300

    def test_page_size_is_part_of_the_cache_key(self, api_client):
        for i in range(3):
            User.objects.create_user(username=f"sized{i}", password="pw12345!")

        small = api_client.get(f"{DASHBOARD_URL}?page_size=1")
        large = api_client.get(f"{DASHBOARD_URL}?page_size=2")

        assert len(small.data["results"]) == 1
        assert len(large.data["results"]) == 2

    def test_timeframe_is_part_of_the_cache_key(self, api_client):
        user = User.objects.create_user(username="old_timer", password="pw12345!")
        lesson = Lesson.objects.create(
            title="Cache lesson",
            slug="cache-lesson",
            summary="Leaderboard cache fixture",
            content="Fixture content",
            order=1,
        )
        progress = LessonProgress.objects.create(
            user=user, lesson=lesson, completed=True, score=100
        )
        # Earned a month ago: counts for the all-time board, not the weekly one.
        LessonProgress.objects.filter(pk=progress.pk).update(
            updated_at=timezone.now() - timedelta(days=30)
        )

        all_time = api_client.get(DASHBOARD_URL)
        weekly = api_client.get(f"{DASHBOARD_URL}?timeframe=weekly")

        assert all_time.data["results"][0]["xp"] == 100
        assert weekly.data["results"][0]["xp"] == 0


def _dashboard_names(client):
    return [row["username"] for row in client.get(DASHBOARD_URL).data["results"]]


def _hall_of_fame_names(client, query=""):
    response = client.get(f"{HALL_OF_FAME_URL}{query}")
    return [row["username"] for row in response.data["leaderboard"]]


@pytest.mark.django_db
class TestLeaderboardCacheInvalidation:
    """A user change has to drop the cached leaderboard pages (issue #3569)."""

    def test_rename_refreshes_dashboard_leaderboard(self, api_client):
        user = User.objects.create_user(username="before_name", password="pw12345!")
        assert _dashboard_names(api_client) == ["before_name"]

        user.username = "after_name"
        user.save()

        assert _dashboard_names(api_client) == ["after_name"]

    def test_rename_refreshes_hall_of_fame_leaderboard(self, api_client):
        user = User.objects.create_user(username="before_name", password="pw12345!")
        assert _hall_of_fame_names(api_client) == ["before_name"]

        user.username = "after_name"
        user.save()

        response = api_client.get(HALL_OF_FAME_URL)
        assert [row["username"] for row in response.data["leaderboard"]] == [
            "after_name"
        ]
        assert response.data["leaderboard"][0]["avatar_url"] == (
            "https://github.com/after_name.png"
        )

    def test_rename_refreshes_every_cached_variant(self, api_client):
        user = User.objects.create_user(username="before_name", password="pw12345!")
        # Fill several keys: timeframe, page size, period and username search.
        api_client.get(f"{DASHBOARD_URL}?timeframe=weekly&page_size=5")
        assert _hall_of_fame_names(api_client, "?time_period=weekly") == ["before_name"]
        assert _hall_of_fame_names(api_client, "?username=name") == ["before_name"]

        user.username = "after_name"
        user.save()

        weekly = api_client.get(f"{DASHBOARD_URL}?timeframe=weekly&page_size=5")
        assert [row["username"] for row in weekly.data["results"]] == ["after_name"]
        assert _hall_of_fame_names(api_client, "?time_period=weekly") == ["after_name"]
        assert _hall_of_fame_names(api_client, "?username=name") == ["after_name"]

    def test_deleted_user_leaves_the_leaderboards(self, api_client):
        User.objects.create_user(username="stays", password="pw12345!")
        leaver = User.objects.create_user(username="leaves", password="pw12345!")
        assert sorted(_dashboard_names(api_client)) == ["leaves", "stays"]
        assert sorted(_hall_of_fame_names(api_client)) == ["leaves", "stays"]

        leaver.delete()

        assert _dashboard_names(api_client) == ["stays"]
        assert _hall_of_fame_names(api_client) == ["stays"]

    def test_last_login_save_keeps_the_cached_page(self, api_client):
        user = User.objects.create_user(username="signs_in", password="pw12345!")
        api_client.get(DASHBOARD_URL)
        api_client.get(HALL_OF_FAME_URL)

        user.last_login = timezone.now()
        user.save(update_fields=["last_login"])

        assert cache.get("leaderboard_page_all_20_1") is not None
        assert cache.get("leaderboard_hof_all_time_p1_l50_unone") is not None
