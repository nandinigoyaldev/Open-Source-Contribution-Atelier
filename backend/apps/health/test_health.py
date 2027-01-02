"""
Tests for the liveness and readiness probes through the full middleware stack.
"""

from unittest.mock import AsyncMock, patch

import pytest
from django.conf import settings
from django.core.cache import caches
from django.db import OperationalError
from rest_framework.test import APIClient

PROBE_MIDDLEWARE = "apps.health.middleware.HealthProbeMiddleware"


@pytest.fixture
def api_client():
    return APIClient()


# --- middleware order ------------------------------------------------------


@pytest.mark.parametrize(
    "later",
    [
        "apps.core.middleware.perf_tracking.PerformanceTrackingMiddleware",
        "apps.core.middleware.db_pool_monitor.DatabasePoolMonitorMiddleware",
        "apps.core.middleware.db_pool_monitor.DatabaseConnectionReaperMiddleware",
        "django.contrib.sessions.middleware.SessionMiddleware",
        "apps.localization.middleware.LocaleMiddleware",
    ],
)
def test_probes_are_answered_before_middleware_with_dependencies(later):
    middleware = settings.MIDDLEWARE

    assert middleware.index(PROBE_MIDDLEWARE) < middleware.index(later)


# --- liveness --------------------------------------------------------------


# These tests have no django_db mark, so any database access makes them fail.
@pytest.mark.parametrize("path", ["/health/live/", "/api/v1/health/live/"])
def test_live_needs_no_database(api_client, path):
    response = api_client.get(path)

    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


def test_live_ignores_a_session_cookie(api_client):
    api_client.cookies["sessionid"] = "a" * 32

    response = api_client.get("/health/live/")

    assert response.status_code == 200
    assert "sessionid" not in response.cookies


def test_live_keeps_security_and_cors_headers(api_client):
    origin = settings.CORS_ALLOWED_ORIGINS[0]

    response = api_client.get("/health/live/", HTTP_ORIGIN=origin)

    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "Content-Security-Policy" in response.headers
    assert "Access-Control-Allow-Origin" in response.headers


def test_live_rejects_writes(api_client):
    assert api_client.post("/health/live/").status_code == 405


# --- readiness -------------------------------------------------------------


@pytest.mark.django_db
def test_ready_with_a_real_database(api_client):
    response = api_client.get("/health/ready/")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


@pytest.mark.django_db
def test_database_outage_fails_readiness_but_not_liveness(api_client):
    error = OperationalError('connection to server at "db.internal" failed')
    with patch("apps.health.views._ping_database", side_effect=error):
        ready = api_client.get("/health/ready/")
        live = api_client.get("/health/live/")

    assert ready.status_code == 503
    assert ready.json() == {"status": "not_ready", "unhealthy": 1}
    assert live.status_code == 200


@pytest.mark.django_db
def test_redis_outage_fails_readiness_but_not_liveness(api_client):
    error = ConnectionError("Error 61 connecting to redis.internal:6379.")
    # Every cache call fails, including the ones other middleware would make.
    with (
        patch.object(type(caches["default"]), "get", side_effect=error),
        patch.object(type(caches["default"]), "set", side_effect=error),
    ):
        ready = api_client.get("/health/ready/")
        live = api_client.get("/health/live/")

    assert ready.status_code == 503
    assert ready.json() == {"status": "not_ready", "unhealthy": 1}
    assert live.status_code == 200


# --- overall health --------------------------------------------------------


@pytest.mark.django_db
def test_health_view_success(api_client):
    result = {"status": "healthy", "timestamp": 0, "checks": {}}
    with patch(
        "apps.health.views.HealthChecker.run_checks", AsyncMock(return_value=result)
    ):
        response = api_client.get("/health/")

    assert response.status_code == 200
    assert response.json() == result


# --- error details ---------------------------------------------------------


def _leaky_error():
    return OperationalError('connection to server at "db.internal", user "admin"')


@pytest.mark.django_db
def test_partition_health_hides_error_details(api_client):
    with patch(
        "apps.core.partitioning.verify_partition_health", side_effect=_leaky_error()
    ):
        response = api_client.get("/health/db/partitions/")

    assert response.status_code == 503
    assert response.json()["status"] == "unhealthy"
    assert "db.internal" not in response.content.decode()


@pytest.mark.django_db
def test_replication_lag_hides_error_details(api_client):
    lag_info = [
        {
            "alias": "replica",
            "lag_seconds": None,
            "status": "error",
            "error": str(_leaky_error()),
        }
    ]
    with patch(
        "config.db_router.PrimaryReplicaRouter.get_replica_lag_info",
        return_value=lag_info,
    ):
        response = api_client.get("/health/db/replication-lag/")

    assert response.status_code == 503
    assert response.json()["replicas"] == [
        {"alias": "replica", "lag_seconds": None, "status": "error"}
    ]
