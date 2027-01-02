import pytest

from .query_budget import (
    ENDPOINT_QUERY_BUDGETS,
    QueryBudgetExceeded,
    assert_max_queries,
    format_executed_queries,
)


def test_passes_when_within_budget():
    with assert_max_queries(3, label="lessons_list") as executed:
        executed.extend(["SELECT 1", "SELECT 2"])
    assert len(executed) == 2


def test_fails_with_executed_queries_when_budget_exceeded():
    with pytest.raises(QueryBudgetExceeded) as exc_info:
        with assert_max_queries(2, label="dashboard_summary") as executed:
            executed.extend(
                [
                    "SELECT * FROM users WHERE id = 1",
                    "SELECT * FROM lessons LIMIT 20",
                    "SELECT * FROM progress WHERE user_id = 1",
                ]
            )
    msg = str(exc_info.value)
    assert "dashboard_summary" in msg
    assert "executed 3 queries (max allowed: 2)" in msg
    assert "SELECT * FROM users WHERE id = 1" in msg
    assert "SELECT * FROM lessons LIMIT 20" in msg
    assert "SELECT * FROM progress WHERE user_id = 1" in msg


def test_at_least_five_high_traffic_endpoints_have_conservative_budgets():
    assert len(ENDPOINT_QUERY_BUDGETS) >= 5
    for endpoint, budget in ENDPOINT_QUERY_BUDGETS.items():
        assert isinstance(endpoint, str) and endpoint
        assert isinstance(budget, int) and budget >= 4


def test_format_executed_queries_numbers_each_sql_statement():
    formatted = format_executed_queries(
        ["SELECT A", "SELECT B"], max_queries=1, label="test_ep"
    )
    assert "1. SELECT A" in formatted
    assert "2. SELECT B" in formatted
