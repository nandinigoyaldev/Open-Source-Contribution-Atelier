from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional

DEFAULT_ONBOARDING_STEPS: List[str] = [
    "complete_profile",
    "connect_github",
    "first_lesson",
    "first_pr",
]


@dataclass
class OnboardingChecklistState:
    completed_steps: Dict[str, str] = field(default_factory=dict)
    dismissed_at: Optional[str] = None
    steps: List[str] = field(default_factory=lambda: list(DEFAULT_ONBOARDING_STEPS))


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def mark_step_completed(
    state: OnboardingChecklistState, step_id: str, completed_at: Optional[str] = None
) -> dict:
    """Record a step completion with an ISO-8601 UTC timestamp (idempotent)."""
    if step_id not in state.steps:
        raise ValueError(f"Unknown onboarding step: {step_id}")
    if step_id not in state.completed_steps:
        state.completed_steps[step_id] = completed_at or _utc_now_iso()
    return get_checklist_payload(state)


def dismiss_checklist(
    state: OnboardingChecklistState, dismissed_at: Optional[str] = None
) -> dict:
    """Permanently dismiss the onboarding checklist for the user."""
    if not state.dismissed_at:
        state.dismissed_at = dismissed_at or _utc_now_iso()
    return get_checklist_payload(state)


def get_checklist_payload(state: OnboardingChecklistState) -> dict:
    """Return the single API payload containing step state, completion timestamps, and visibility."""
    items = [
        {
            "id": step_id,
            "completed": step_id in state.completed_steps,
            "completed_at": state.completed_steps.get(step_id),
        }
        for step_id in state.steps
    ]
    all_completed = all(item["completed"] for item in items)
    dismissed = state.dismissed_at is not None
    return {
        "steps": items,
        "completed_count": sum(1 for item in items if item["completed"]),
        "total_count": len(items),
        "all_completed": all_completed,
        "dismissed": dismissed,
        "dismissed_at": state.dismissed_at,
        "visible": not (all_completed or dismissed),
    }
