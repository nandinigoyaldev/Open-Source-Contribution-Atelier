from datetime import date, datetime, timezone

from .streak_freeze import StreakFreezeState, evaluate_streak_with_freeze


def test_consumes_one_freeze_for_single_missed_day():
    state = StreakFreezeState(
        current_streak=5,
        remaining_freezes=2,
        last_active_date=date(2026, 12, 10),
    )
    res = evaluate_streak_with_freeze(
        state, datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
    )
    assert res["streak_broken"] is False
    assert res["streak"] == 6
    assert res["freezes_before"] == 2
    assert res["remaining_freezes"] == 1
    assert res["consumed_dates"] == ["2026-12-11"]
    assert len(state.activity_feed) == 1
    assert state.activity_feed[0]["type"] == "streak_freeze_consumed"


def test_does_not_consume_freeze_twice_for_same_day():
    state = StreakFreezeState(
        current_streak=5,
        remaining_freezes=2,
        last_active_date=date(2026, 12, 10),
        frozen_dates={date(2026, 12, 11)},
    )
    res = evaluate_streak_with_freeze(
        state, datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
    )
    assert res["streak_broken"] is False
    assert res["remaining_freezes"] == 2
    assert res["consumed_dates"] == []


def test_breaks_streak_when_freezes_exhausted():
    state = StreakFreezeState(
        current_streak=7,
        remaining_freezes=0,
        last_active_date=date(2026, 12, 10),
    )
    res = evaluate_streak_with_freeze(
        state, datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
    )
    assert res["streak_broken"] is True
    assert res["streak"] == 1
    assert res["remaining_freezes"] == 0


def test_respects_user_timezone_boundary():
    state = StreakFreezeState(
        current_streak=3,
        remaining_freezes=1,
        last_active_date=date(2026, 12, 10),
    )
    # 2026-12-11 20:00 UTC is 2026-12-12 01:30 IST (Asia/Kolkata)
    ts = datetime(2026, 12, 11, 20, 0, tzinfo=timezone.utc)
    res = evaluate_streak_with_freeze(state, ts, tz_name="Asia/Kolkata")
    assert res["consumed_dates"] == ["2026-12-11"]
    assert res["remaining_freezes"] == 0
    assert state.last_active_date == date(2026, 12, 12)
