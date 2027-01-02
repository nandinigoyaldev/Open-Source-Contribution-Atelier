from datetime import datetime, timezone

import pytest

from .audit_log import FeatureFlagAuditLog


def test_records_create_toggle_and_delete_with_diff():
    log = FeatureFlagAuditLog()
    t1 = datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 19, 10, 5, tzinfo=timezone.utc)
    t3 = datetime(2026, 12, 19, 10, 10, tzinfo=timezone.utc)

    created = log.record_mutation(
        flag_key="new_dashboard",
        action="create",
        actor="admin@example.com",
        before=None,
        after={"enabled": False, "rollout": 0},
        timestamp=t1,
    )
    assert created.action == "create"
    assert created.actor == "admin@example.com"
    assert created.before is None
    assert created.after == {"enabled": False, "rollout": 0}
    assert created.diff["enabled"] == {"before": None, "after": False}

    toggled = log.record_mutation(
        flag_key="new_dashboard",
        action="update",
        actor="ops@example.com",
        before={"enabled": False, "rollout": 0},
        after={"enabled": True, "rollout": 50},
        timestamp=t2,
    )
    assert toggled.diff == {
        "enabled": {"before": False, "after": True},
        "rollout": {"before": 0, "after": 50},
    }

    deleted = log.record_mutation(
        flag_key="new_dashboard",
        action="delete",
        actor="admin@example.com",
        before={"enabled": True, "rollout": 50},
        after=None,
        timestamp=t3,
    )
    assert deleted.before == {"enabled": True, "rollout": 50}
    assert deleted.after is None

    history = log.get_history("new_dashboard", is_authorized=True)
    assert [e.action for e in history] == ["create", "update", "delete"]


def test_history_is_scoped_per_flag_and_requires_authorization():
    log = FeatureFlagAuditLog()
    log.record_mutation(
        "flag_a", "create", "admin", before=None, after={"enabled": True}
    )
    log.record_mutation(
        "flag_b", "create", "admin", before=None, after={"enabled": False}
    )

    assert len(log.get_history("flag_a", is_authorized=True)) == 1
    assert log.get_history("flag_a", is_authorized=True)[0].flag_key == "flag_a"

    with pytest.raises(PermissionError):
        log.get_history("flag_a", is_authorized=False)
