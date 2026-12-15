"""Tests for deterministic ML triage fallback on timeout, error, and unavailable model."""

import time
from types import SimpleNamespace

from apps.ml_triage.services.models import MLModel, rule_based_triage


def _fake_issue(title: str, body: str = "") -> SimpleNamespace:
    return SimpleNamespace(id=1, title=title, body=body)


def test_rule_based_triage_uses_keywords_and_paths():
    result = rule_based_triage(
        "Fix 500 crash in auth endpoint",
        "Traceback observed on login",
        paths=["backend/apps/accounts/views.py"],
    )
    assert result["category"] == "bug"
    assert result["priority"] == "high"
    assert "type:bug" in result["labels"]
    assert "priority:high" in result["labels"]
    assert "area:backend" in result["labels"]


def test_triage_falls_back_when_model_unavailable():
    model = MLModel()
    result = model.triage_with_fallback(
        _fake_issue("Update README typo", "Fix spelling in docs"),
        paths=["docs/README.md"],
    )
    assert result["source"] == "fallback"
    assert result["fallback_reason"] == "model_unavailable"
    assert result["category"] == "documentation"
    assert result["priority"] == "low"


def test_triage_falls_back_on_model_error():
    model = MLModel()
    model.is_trained = True
    model.category_model = object()
    model.priority_model = object()

    def _boom(_issue):
        raise RuntimeError("inference backend down")

    model.predict_category = _boom  # type: ignore[method-assign]

    result = model.triage_with_fallback(
        _fake_issue("SQL injection vulnerability in search"),
    )
    assert result["source"] == "fallback"
    assert result["fallback_reason"] == "error"
    assert result["category"] == "security"
    assert result["priority"] == "critical"


def test_triage_falls_back_on_timeout_within_budget():
    model = MLModel()
    model.is_trained = True
    model.category_model = object()
    model.priority_model = object()

    def _slow(_issue):
        time.sleep(0.5)
        return ("bug", 0.9)

    model.predict_category = _slow  # type: ignore[method-assign]

    started = time.monotonic()
    result = model.triage_with_fallback(
        _fake_issue("Add pytest coverage for billing"),
        timeout_seconds=0.05,
    )
    elapsed = time.monotonic() - started

    assert result["source"] == "fallback"
    assert result["fallback_reason"] == "timeout"
    assert result["category"] == "testing"
    assert elapsed < 0.35


def test_triage_returns_model_source_on_success():
    model = MLModel()
    model.is_trained = True
    model.category_model = object()
    model.priority_model = object()
    model.predict_category = lambda _issue: ("enhancement", 0.91)  # type: ignore[method-assign]
    model.predict_priority = lambda _issue: ("high", 0.88)  # type: ignore[method-assign]

    result = model.triage_with_fallback(_fake_issue("Add dark mode"))
    assert result["source"] == "model"
    assert result["fallback_reason"] is None
    assert result["category"] == "enhancement"
    assert result["priority"] == "high"
    assert result["labels"] == ["type:enhancement", "priority:high"]
