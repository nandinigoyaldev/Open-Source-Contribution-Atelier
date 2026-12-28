# Database Query Budget Tests

Use assert_max_queries from backend/tests/query_budget.py to guard high-traffic endpoints against N+1 regressions.

## Adding a Budget to a New Test
1. Register a conservative ceiling in ENDPOINT_QUERY_BUDGETS inside backend/tests/query_budget.py (leave small headroom so minor auth/session queries do not cause flaky failures).
2. Wrap the request call in your pytest test with:
   with assert_max_queries(ENDPOINT_QUERY_BUDGETS['your_endpoint'], label='your_endpoint'):
       response = client.get('/api/your-endpoint/')
3. When the budget is exceeded, the assertion fails with QueryBudgetExceeded and prints every executed SQL query in order so you can spot N+1 loops immediately.

## Current Budgets
- dashboard_summary: 8
- lessons_list: 6
- notifications_list: 5
- organizations_list: 6
- activity_feed_list: 7
