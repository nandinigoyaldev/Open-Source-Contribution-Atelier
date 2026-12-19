from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import List, Optional, Set
from zoneinfo import ZoneInfo


@dataclass
class StreakFreezeState:
    current_streak: int = 0
    remaining_freezes: int = 0
    last_active_date: Optional[date] = None
    frozen_dates: Set[date] = field(default_factory=set)
    activity_feed: List[dict] = field(default_factory=list)


def to_user_local_date(ts: datetime, tz_name: str = "UTC") -> date:
    """Convert a timezone-aware (or naive UTC) datetime to the learner local date."""
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=ZoneInfo("UTC"))
    return ts.astimezone(ZoneInfo(tz_name)).date()


def evaluate_streak_with_freeze(
    state: StreakFreezeState,
    activity_ts: datetime,
    tz_name: str = "UTC",
) -> dict:
    """
    Evaluate a learner activity timestamp against their streak state.
    - Consumes at most one freeze per missed day automatically.
    - Never consumes a freeze twice for the same calendar day.
    - Logs each freeze consumption in state.activity_feed.
    """
    today = to_user_local_date(activity_ts, tz_name)
    freezes_before = state.remaining_freezes
    consumed_dates: List[date] = []

    if state.last_active_date is None:
        state.current_streak = 1
        state.last_active_date = today
        return {
            "streak": state.current_streak,
            "remaining_freezes": state.remaining_freezes,
            "freezes_before": freezes_before,
            "consumed_dates": [],
            "streak_broken": False,
        }

    gap = (today - state.last_active_date).days
    if gap <= 0:
        return {
            "streak": state.current_streak,
            "remaining_freezes": state.remaining_freezes,
            "freezes_before": freezes_before,
            "consumed_dates": [],
            "streak_broken": False,
        }

    if gap == 1:
        state.current_streak += 1
        state.last_active_date = today
        return {
            "streak": state.current_streak,
            "remaining_freezes": state.remaining_freezes,
            "freezes_before": freezes_before,
            "consumed_dates": [],
            "streak_broken": False,
        }

    # Missed day(s): check each date strictly between last_active_date and today
    streak_broken = False
    for offset in range(1, gap):
        missed_day = state.last_active_date + timedelta(days=offset)
        if missed_day in state.frozen_dates:
            continue
        if state.remaining_freezes > 0:
            state.remaining_freezes -= 1
            state.frozen_dates.add(missed_day)
            consumed_dates.append(missed_day)
            state.activity_feed.append(
                {
                    "type": "streak_freeze_consumed",
                    "date": missed_day.isoformat(),
                    "remaining_freezes": state.remaining_freezes,
                    "message": f"Streak freeze automatically covered missed day {missed_day.isoformat()}",
                }
            )
        else:
            streak_broken = True
            break

    if streak_broken:
        state.current_streak = 1
    else:
        state.current_streak += 1

    state.last_active_date = today
    return {
        "streak": state.current_streak,
        "remaining_freezes": state.remaining_freezes,
        "freezes_before": freezes_before,
        "consumed_dates": [d.isoformat() for d in consumed_dates],
        "streak_broken": streak_broken,
    }
