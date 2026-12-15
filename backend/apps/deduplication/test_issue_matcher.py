"""
Unit tests for the issue duplicate detection matching service.
"""

from datetime import timedelta
from typing import Any, cast

import pytest
from django.utils import timezone

from apps.deduplication.issue_matcher import (
    compute_issue_similarity,
    extract_token_set,
    find_similar_issues,
    normalize_text,
    tokenize,
)
from apps.issues.models import IssueReport


class TestTextNormalizationAndStopwords:
    def test_normalize_strips_prefixes_punctuation_and_case(self):
        raw = "[Bug] UI: Login_Button doesn't respond on Safari!"
        normalized = normalize_text(raw, strip_prefixes=True)
        assert normalized == "ui login button doesn t respond on safari"

    def test_tokenize_removes_stopwords_and_single_chars(self):
        tokens = tokenize("The login button is not working on the mobile page")
        assert "the" not in tokens
        assert "is" not in tokens
        assert "on" not in tokens
        assert tokens == ["login", "button", "working", "mobile", "page"]

    def test_stopwords_only_input_yields_empty_tokens(self):
        assert extract_token_set("This is on the and for with") == frozenset()

    def test_preserves_numeric_tokens(self):
        tokens = tokenize("Broken link in lesson 1 returns 404")
        assert "1" in tokens
        assert "404" in tokens


class TestRepresentativeIssuePairs:
    def test_near_identical_with_different_stopwords_scores_high(self):
        score = compute_issue_similarity(
            "The login button is not working on mobile",
            "When I tap the login button on my phone nothing happens",
            "[Bug] Login button working mobile",
            "Tap login button phone nothing happens",
        )
        assert score >= 0.8

    def test_paraphrased_same_bug_exceeds_threshold(self):
        score = compute_issue_similarity(
            "Broken link in lesson 1",
            "Clicking the link gives 404 on the lesson page",
            "Lesson 1 has a broken link",
            "The link returns a 404 error when clicked",
        )
        assert score >= 0.5

    def test_unrelated_issues_score_zero_or_very_low(self):
        score = compute_issue_similarity(
            "Dark mode contrast is too low on navbar",
            "Text is hard to read in dark theme",
            "Docker compose fails on Apple Silicon",
            "Postgres container exits with code 137",
        )
        assert score == 0.0

    def test_single_incidental_word_overlap_is_ignored(self):
        score = compute_issue_similarity(
            "Profile avatar upload fails",
            "Cannot upload PNG image in profile settings",
            "Lesson quiz submit fails",
            "Clicking submit throws 500 response",
        )
        assert score == 0.0

    def test_empty_inputs_return_zero(self):
        assert compute_issue_similarity("", "", "Broken link", "404 error") == 0.0
        assert compute_issue_similarity("Broken link", "404", "", "") == 0.0


class TestFindSimilarIssuesInMemory:
    def test_returns_at_most_top_three_sorted_by_similarity(self):
        candidates = [
            {
                "id": 1,
                "title": "Git terminal clears command history on resize",
                "description": "Resizing browser window clears terminal commands",
                "status": "Open",
            },
            {
                "id": 2,
                "title": "Git terminal loses command history when window resizes",
                "description": "Command history disappears after resizing browser window",
                "status": "Open",
            },
            {
                "id": 3,
                "title": "Terminal command history reset after resize",
                "description": "Browser resize wipes git terminal history",
                "status": "Open",
            },
            {
                "id": 4,
                "title": "Git terminal history font size too small",
                "description": "Terminal history text is hard to read after resize",
                "status": "Open",
            },
            {
                "id": 5,
                "title": "Docker build fails on Windows",
                "description": "Line endings break entrypoint script",
                "status": "Open",
            },
        ]

        matches = find_similar_issues(
            "Git terminal clears command history on resize",
            "Resizing browser window wipes terminal command history",
            candidates=candidates,
        )

        assert len(matches) == 3
        scores = [m["similarity"] for m in matches]
        assert scores == sorted(scores, reverse=True)
        assert matches[0]["id"] == 1
        assert matches[0]["url"] == "/issues/1"
        assert 5 not in [m["id"] for m in matches]

    def test_ignores_closed_and_resolved_candidates(self):
        candidates = [
            {
                "id": 10,
                "title": "Broken link in lesson 1",
                "description": "Clicking the link gives 404",
                "status": "Closed",
            },
            {
                "id": 11,
                "title": "Broken link in lesson 1",
                "description": "Clicking the link gives 404",
                "status": "Resolved",
            },
        ]

        matches = find_similar_issues(
            "Broken link in lesson 1",
            "Clicking the link gives 404",
            candidates=candidates,
        )
        assert matches == []


@pytest.mark.django_db
class TestFindSimilarIssuesDatabase:
    def test_queries_only_recent_open_issues(self):
        issue_manager = cast(Any, IssueReport).objects
        open_recent = issue_manager.create(
            title="Broken link in lesson 1",
            description="Clicking the link gives 404 error",
            status=IssueReport.Status.OPEN,
            issue_type=IssueReport.IssueType.BUG,
            url_path="/lessons/1",
        )
        issue_manager.create(
            title="Broken link in lesson 1",
            description="Clicking the link gives 404 error",
            status=IssueReport.Status.CLOSED,
        )
        stale_open = issue_manager.create(
            title="Broken link in lesson 1",
            description="Clicking the link gives 404 error",
            status=IssueReport.Status.OPEN,
        )
        issue_manager.filter(pk=stale_open.pk).update(
            created_at=timezone.now() - timedelta(days=120)
        )

        matches = find_similar_issues(
            "Lesson 1 broken link",
            "The link returns 404 when clicked",
        )

        assert len(matches) == 1
        assert matches[0]["id"] == open_recent.id
        assert matches[0]["url"] == f"/issues/{open_recent.id}"
        assert matches[0]["url_path"] == "/lessons/1"
