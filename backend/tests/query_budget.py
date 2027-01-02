from contextlib import contextmanager
from typing import Iterator, List, Optional


class QueryBudgetExceeded(AssertionError):
    """Raised when a block executes more database queries than its budget."""


def format_executed_queries(
    queries: List[str], max_queries: int, label: str = "request"
) -> str:
    lines = [
        f"Query budget exceeded for {label}: executed {len(queries)} queries (max allowed: {max_queries}).",
        "Executed queries:",
    ]
    for idx, sql in enumerate(queries, start=1):
        lines.append(f"  {idx}. {sql}")
    return "\n".join(lines)


@contextmanager
def assert_max_queries(
    max_queries: int,
    *,
    label: str = "request",
    connection=None,
) -> Iterator[List[str]]:
    """
    Assert that a code block executes at most `max_queries` SQL statements.

    Uses Django `CaptureQueriesContext` when a DB connection is provided (or available).
    When exceeded, raises `QueryBudgetExceeded` containing every executed query.
    """
    executed: List[str] = []

    if connection is None:
        try:
            from django.db import connection as default_connection

            connection = default_connection
        except Exception:
            yield executed
            if len(executed) > max_queries:
                raise QueryBudgetExceeded(
                    format_executed_queries(executed, max_queries, label)
                )
            return

    from django.test.utils import CaptureQueriesContext

    with CaptureQueriesContext(connection) as ctx:
        yield executed
        executed.extend(q.get("sql", str(q)) for q in ctx.captured_queries)

    if len(executed) > max_queries:
        raise QueryBudgetExceeded(format_executed_queries(executed, max_queries, label))


# Conservative query budgets for high-traffic list endpoints (headroom to avoid flaky CI)
ENDPOINT_QUERY_BUDGETS = {
    "dashboard_summary": 8,
    "lessons_list": 6,
    "notifications_list": 5,
    "organizations_list": 6,
    "activity_feed_list": 7,
}
