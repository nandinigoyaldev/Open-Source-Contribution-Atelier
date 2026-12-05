from typing import Any, cast

import pytest
from rest_framework.test import APIClient

from apps.issues.models import IssueReport


@pytest.fixture
def api_client():
    return APIClient()


@pytest.mark.django_db
class TestIssueDuplicateDetectionAPI:
    def test_check_duplicates_returns_top_three_similar_open_issues(self, api_client):
        issue_manager = cast(Any, IssueReport).objects
        issue_manager.create(
            title="Login button does not respond on Safari",
            description="Clicking the login button on Safari does nothing",
            status=IssueReport.Status.OPEN,
            issue_type=IssueReport.IssueType.BUG,
            url_path="/login",
        )
        issue_manager.create(
            title="Safari login button unresponsive",
            description="Tapping login button in Safari browser fails",
            status=IssueReport.Status.OPEN,
            issue_type=IssueReport.IssueType.UI,
            url_path="/login",
        )
        issue_manager.create(
            title="Login button broken in Safari mobile",
            description="Submit login button fails on Safari",
            status=IssueReport.Status.OPEN,
            issue_type=IssueReport.IssueType.BUG,
        )
        issue_manager.create(
            title="Login button styling on Safari",
            description="Safari login button border color looks off",
            status=IssueReport.Status.OPEN,
            issue_type=IssueReport.IssueType.UI,
        )
        issue_manager.create(
            title="Closed Safari login button bug",
            description="Clicking the login button on Safari does nothing",
            status=IssueReport.Status.CLOSED,
        )

        response = api_client.post(
            "/api/issues/check-duplicates/",
            {
                "title": "The login button is not working on Safari",
                "description": "When clicking the login button in Safari nothing happens",
            },
            format="json",
        )

        assert response.status_code == 200
        assert response.data["has_duplicates"] is True
        matches = response.data["matches"]
        assert len(matches) == 3
        for match in matches:
            assert match["status"] == "Open"
            assert match["url"] == f"/issues/{match['id']}"
            assert match["similarity"] >= 0.25

    def test_check_duplicates_returns_empty_for_distinct_issue(self, api_client):
        issue_manager = cast(Any, IssueReport).objects
        issue_manager.create(
            title="Docker compose fails on Windows",
            description="Postgres container exits immediately",
            status=IssueReport.Status.OPEN,
        )

        response = api_client.post(
            "/api/issues/check-duplicates/",
            {
                "title": "Dark mode contrast too low in navbar",
                "description": "Text is hard to read against dark background",
            },
            format="json",
        )

        assert response.status_code == 200
        assert response.data["has_duplicates"] is False
        assert response.data["matches"] == []

    def test_check_duplicates_requires_title_or_description(self, api_client):
        response = api_client.post(
            "/api/issues/check-duplicates/",
            {"title": "   ", "description": ""},
            format="json",
        )
        assert response.status_code == 400

    def test_create_with_check_duplicates_requires_confirmation_then_succeeds(
        self, api_client
    ):
        issue_manager = cast(Any, IssueReport).objects
        existing = issue_manager.create(
            title="Broken link in lesson 1",
            description="Clicking the link gives 404 error",
            status=IssueReport.Status.OPEN,
        )

        blocked = api_client.post(
            "/api/issues/?check_duplicates=true",
            {
                "title": "Lesson 1 broken link",
                "description": "Clicking the link returns 404",
                "issue_type": "Bug",
            },
            format="json",
        )
        assert blocked.status_code == 409
        assert blocked.data["requires_confirmation"] is True
        assert len(blocked.data["matches"]) == 1
        assert blocked.data["matches"][0]["id"] == existing.id
        assert issue_manager.count() == 1

        confirmed = api_client.post(
            "/api/issues/?check_duplicates=true",
            {
                "title": "Lesson 1 broken link",
                "description": "Clicking the link returns 404",
                "issue_type": "Bug",
                "confirm_distinct": True,
            },
            format="json",
        )
        assert confirmed.status_code == 201
        assert issue_manager.count() == 2
