import pytest

from .checklist_service import (
    DEFAULT_ONBOARDING_STEPS,
    OnboardingChecklistState,
    dismiss_checklist,
    get_checklist_payload,
    mark_step_completed,
)


def test_partial_completion_keeps_checklist_visible_with_timestamps():
    state = OnboardingChecklistState()
    payload = mark_step_completed(
        state, "complete_profile", "2026-12-19T06:00:00+00:00"
    )
    assert payload["completed_count"] == 1
    assert payload["all_completed"] is False
    assert payload["visible"] is True
    first = next(s for s in payload["steps"] if s["id"] == "complete_profile")
    assert first["completed"] is True
    assert first["completed_at"] == "2026-12-19T06:00:00+00:00"


def test_full_completion_hides_checklist():
    state = OnboardingChecklistState()
    for step in DEFAULT_ONBOARDING_STEPS:
        payload = mark_step_completed(state, step)
    assert payload["all_completed"] is True
    assert payload["visible"] is False


def test_dismiss_permanently_hides_checklist():
    state = OnboardingChecklistState()
    payload = dismiss_checklist(state, "2026-12-19T07:00:00+00:00")
    assert payload["dismissed"] is True
    assert payload["dismissed_at"] == "2026-12-19T07:00:00+00:00"
    assert payload["visible"] is False


def test_unknown_step_raises_value_error():
    state = OnboardingChecklistState()
    with pytest.raises(ValueError):
        mark_step_completed(state, "nonexistent_step")
