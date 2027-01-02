"""Auto-routing confidence threshold (issue #3769)."""

from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.test import override_settings

from apps.issue_routing.models import IssueRouting
from apps.issue_routing.services.router import (
    DEFAULT_CONFIDENCE_THRESHOLD,
    IssueRouter,
    get_confidence_threshold,
)

User = get_user_model()
pytestmark = pytest.mark.django_db


def _route_with_score(score):
    user = User.objects.create_user(username="maintainer", email="m@example.com")
    router = IssueRouter()
    match = {
        "user_id": user.id,
        "username": "maintainer",
        "score": score,
        "primary_domains": ["backend"],
    }
    with (
        patch.object(router.domain_detector, "detect_domains", return_value=[]),
        patch.object(
            router.expertise_matcher,
            "match_to_maintainers",
            return_value=[match],
        ),
    ):
        return router.route_issue(
            {"id": "1", "number": 1, "title": "Bug", "body": "Broken"}
        )


def test_default_threshold_preserves_previous_behaviour():
    assert DEFAULT_CONFIDENCE_THRESHOLD == 0.0
    with override_settings():
        assert get_confidence_threshold() == pytest.approx(DEFAULT_CONFIDENCE_THRESHOLD)


@override_settings(ISSUE_ROUTING_CONFIDENCE_THRESHOLD=0.8)
def test_settings_override_is_respected():
    assert get_confidence_threshold() == pytest.approx(0.8)


@override_settings(ISSUE_ROUTING_CONFIDENCE_THRESHOLD=0.8)
def test_below_threshold_is_logged_and_not_assigned(caplog):
    with caplog.at_level("INFO"):
        result = _route_with_score(0.5)
    assert result["routed"] is False
    assert result["primary_assignee"] is None
    routing = IssueRouting.objects.get(id=result["routing_id"])
    assert routing.status == "pending"
    assert routing.primary_assignee is None
    assert "below the configured threshold" in caplog.text
    assert "0.500" in caplog.text


@override_settings(ISSUE_ROUTING_CONFIDENCE_THRESHOLD=0.8)
def test_at_or_above_threshold_still_routes():
    result = _route_with_score(0.9)
    assert result["routed"] is True
    assert result["primary_assignee"] == "maintainer"
