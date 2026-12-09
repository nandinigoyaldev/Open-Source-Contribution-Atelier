"""Table-driven unit tests for plan-change proration calculations."""

import datetime
from decimal import Decimal
from unittest.mock import patch

import pytest

from apps.billing.services import calculate_proration


def _utc(year: int, month: int, day: int, hour: int = 0) -> datetime.datetime:
    return datetime.datetime(year, month, day, hour, 0, 0, tzinfo=datetime.timezone.utc)


# Format:
# (
#   case_id,
#   current_price,
#   new_price,
#   period_start,
#   period_end,
#   frozen_now,
#   cancel_immediately,
#   expected_unused_credit,
#   expected_new_charge,
#   expected_net_amount,
# )
PRORATION_CASES = [
    # 1. Mid-cycle upgrade in a 30-day month (15 of 30 days remaining -> 50% ratio)
    #    Credit: $10.00 * 0.5 = $5.00, New charge: $30.00 * 0.5 = $15.00, Net: $10.00
    (
        "upgrade_mid_30_day_month",
        Decimal("10.00"),
        Decimal("30.00"),
        _utc(2026, 4, 1),
        _utc(2026, 5, 1),
        _utc(2026, 4, 16),
        False,
        Decimal("5.00"),
        Decimal("15.00"),
        Decimal("10.00"),
    ),
    # 2. Mid-cycle downgrade in a 30-day month (15 of 30 days remaining -> 50% ratio)
    #    Credit: $30.00 * 0.5 = $15.00, New charge: $10.00 * 0.5 = $5.00, Net: -$10.00
    (
        "downgrade_mid_30_day_month",
        Decimal("30.00"),
        Decimal("10.00"),
        _utc(2026, 4, 1),
        _utc(2026, 5, 1),
        _utc(2026, 4, 16),
        False,
        Decimal("15.00"),
        Decimal("5.00"),
        Decimal("-10.00"),
    ),
    # 3. Immediate cancellation mid-cycle (10 of 30 days remaining -> 1/3 ratio)
    #    Credit: $30.00 / 3 = $10.00, New charge: $0.00, Net: -$10.00
    (
        "immediate_cancel_mid_cycle",
        Decimal("30.00"),
        Decimal("30.00"),
        _utc(2026, 4, 1),
        _utc(2026, 5, 1),
        _utc(2026, 4, 21),
        True,
        Decimal("10.00"),
        Decimal("0.00"),
        Decimal("-10.00"),
    ),
    # 4. Leap-year February (29 days: 2024-02-01 -> 2024-03-01, change on 2024-02-29)
    #    1 of 29 days remaining -> 1/29 ratio
    #    Credit: $29.00 / 29 = $1.00, New charge: $58.00 / 29 = $2.00, Net: $1.00
    (
        "leap_year_feb_29_upgrade",
        Decimal("29.00"),
        Decimal("58.00"),
        _utc(2024, 2, 1),
        _utc(2024, 3, 1),
        _utc(2024, 2, 29),
        False,
        Decimal("1.00"),
        Decimal("2.00"),
        Decimal("1.00"),
    ),
    # 5. Non-leap-year February (28 days: 2025-02-01 -> 2025-03-01, change on 2025-02-15)
    #    14 of 28 days remaining -> 0.5 ratio
    #    Credit: $28.00 * 0.5 = $14.00, New charge: $14.00 * 0.5 = $7.00, Net: -$7.00
    (
        "non_leap_year_feb_downgrade",
        Decimal("28.00"),
        Decimal("14.00"),
        _utc(2025, 2, 1),
        _utc(2025, 3, 1),
        _utc(2025, 2, 15),
        False,
        Decimal("14.00"),
        Decimal("7.00"),
        Decimal("-7.00"),
    ),
    # 6. Month-end 31-day boundary (2026-01-31 -> 2026-03-03 = 31 days, change on 2026-02-15)
    #    16 of 31 days remaining
    #    Credit: $31.00 * 16/31 = $16.00, New charge: $62.00 * 16/31 = $32.00, Net: $16.00
    (
        "month_end_31_day_upgrade",
        Decimal("31.00"),
        Decimal("62.00"),
        _utc(2026, 1, 31),
        _utc(2026, 3, 3),
        _utc(2026, 2, 15),
        False,
        Decimal("16.00"),
        Decimal("32.00"),
        Decimal("16.00"),
    ),
    # 7. Change at exact period_end -> zero remaining time, zero net amount
    (
        "change_at_period_end",
        Decimal("20.00"),
        Decimal("50.00"),
        _utc(2026, 5, 1),
        _utc(2026, 6, 1),
        _utc(2026, 6, 1),
        False,
        Decimal("0.00"),
        Decimal("0.00"),
        Decimal("0.00"),
    ),
    # 8. Change at exact period_start -> full cycle proration
    (
        "change_at_period_start",
        Decimal("10.00"),
        Decimal("25.00"),
        _utc(2026, 5, 1),
        _utc(2026, 6, 1),
        _utc(2026, 5, 1),
        False,
        Decimal("10.00"),
        Decimal("25.00"),
        Decimal("15.00"),
    ),
]


@pytest.mark.parametrize(
    (
        "case_id",
        "current_price",
        "new_price",
        "period_start",
        "period_end",
        "frozen_now",
        "cancel_immediately",
        "expected_credit",
        "expected_charge",
        "expected_net",
    ),
    PRORATION_CASES,
    ids=[case[0] for case in PRORATION_CASES],
)
def test_calculate_proration_table(
    case_id,
    current_price,
    new_price,
    period_start,
    period_end,
    frozen_now,
    cancel_immediately,
    expected_credit,
    expected_charge,
    expected_net,
):
    with patch("apps.billing.services.timezone.now", return_value=frozen_now):
        result = calculate_proration(
            current_price,
            new_price,
            period_start,
            period_end,
            cancel_immediately=cancel_immediately,
        )

    assert result["unused_credit"] == expected_credit, case_id
    assert result["new_charge"] == expected_charge, case_id
    assert result["net_amount"] == expected_net, case_id
    assert result["effective_at"] == frozen_now, case_id


def test_calculate_proration_rejects_invalid_period():
    start = _utc(2026, 4, 15)
    with pytest.raises(ValueError, match="period_end must be after period_start"):
        calculate_proration(Decimal("10.00"), Decimal("20.00"), start, start)


def test_calculate_proration_half_cent_tie_rounds_half_up():
    result = calculate_proration(
        Decimal("14.14"),
        Decimal("28.00"),
        _utc(2025, 2, 1),
        _utc(2025, 3, 1),
        change_at=_utc(2025, 2, 28),
    )
    assert result["unused_credit"] == Decimal("0.51")
    assert result["new_charge"] == Decimal("1.00")
    assert result["net_amount"] == Decimal("0.49")
