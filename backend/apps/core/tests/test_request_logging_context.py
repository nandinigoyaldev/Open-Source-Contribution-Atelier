import asyncio
from types import SimpleNamespace

from django.test import SimpleTestCase

from apps.core.logging_filters import RequestIdFilter
from apps.core.middleware.request_logging_context import (
    RequestLoggingContextMiddleware,
    get_request_log_context,
)
from apps.core.tenant import clear_current_tenant, set_current_tenant


class RequestLoggingContextMiddlewareTests(SimpleTestCase):
    def _exercise(self, is_async):
        observed = {}
        request = SimpleNamespace(
            path_info="/unmatched",
            request_id="req-context-test",
            user=SimpleNamespace(is_authenticated=True, pk=42),
            resolver_match=SimpleNamespace(route="api/widgets/"),
        )

        def record_context(request):
            record = SimpleNamespace()
            RequestIdFilter().filter(record)
            observed.update(vars(record))
            return None

        if is_async:

            async def get_response(request):
                return record_context(request)

        else:
            get_response = record_context

        middleware = RequestLoggingContextMiddleware(get_response)
        set_current_tenant(17, 42)
        try:
            asyncio.run(middleware(request)) if is_async else middleware(request)
        finally:
            clear_current_tenant()

        self.assertEqual(
            tuple(observed.values()), ("req-context-test", 42, 17, "api/widgets/")
        )
        self.assertFalse(get_request_log_context())

    def test_sync_and_async_request_context(self):
        self._exercise(False)
        self._exercise(True)
