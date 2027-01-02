from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


@dataclass
class FlagAuditEntry:
    flag_key: str
    action: str  # "create" | "update" | "delete"
    actor: str
    timestamp: str
    before: Optional[Dict[str, Any]]
    after: Optional[Dict[str, Any]]
    diff: Dict[str, Dict[str, Any]]


def compute_diff(
    before: Optional[Dict[str, Any]],
    after: Optional[Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    before_data = before or {}
    after_data = after or {}
    keys = sorted(set(before_data.keys()) | set(after_data.keys()))
    diff: Dict[str, Dict[str, Any]] = {}
    for key in keys:
        old_val = before_data.get(key)
        new_val = after_data.get(key)
        if old_val != new_val:
            diff[key] = {"before": old_val, "after": new_val}
    return diff


@dataclass
class FeatureFlagAuditLog:
    """In-memory / repository-agnostic audit log for feature flag mutations."""

    _entries: List[FlagAuditEntry] = field(default_factory=list)

    def record_mutation(
        self,
        flag_key: str,
        action: str,
        actor: str,
        before: Optional[Dict[str, Any]] = None,
        after: Optional[Dict[str, Any]] = None,
        timestamp: Optional[datetime] = None,
    ) -> FlagAuditEntry:
        if action not in {"create", "update", "delete"}:
            raise ValueError(f"Unsupported flag audit action: {action}")
        ts = (
            (timestamp or datetime.now(timezone.utc))
            .astimezone(timezone.utc)
            .isoformat()
        )
        before_copy = deepcopy(before) if before is not None else None
        after_copy = deepcopy(after) if after is not None else None
        entry = FlagAuditEntry(
            flag_key=flag_key,
            action=action,
            actor=actor,
            timestamp=ts,
            before=before_copy,
            after=after_copy,
            diff=compute_diff(before_copy, after_copy),
        )
        self._entries.append(entry)
        return entry

    def get_history(
        self, flag_key: str, *, is_authorized: bool
    ) -> List[FlagAuditEntry]:
        """Return audit history for a single flag to authorized callers only."""
        if not is_authorized:
            raise PermissionError("Not authorized to view feature flag audit history.")
        return [entry for entry in self._entries if entry.flag_key == flag_key]
