"""
Answers the liveness and readiness probes before the rest of the middleware.
"""

from apps.health.views import health_live_view, health_ready_view

# The health URLs are mounted at the root and under /api/v1/ (config/urls.py).
PROBE_VIEWS = {
    "/health/live/": health_live_view,
    "/api/v1/health/live/": health_live_view,
    "/health/ready/": health_ready_view,
    "/api/v1/health/ready/": health_ready_view,
}


class HealthProbeMiddleware:
    """
    Keep the probes independent of middleware that needs the database or Redis.

    The pool monitor, sessions and locale handling use them on every request.
    During an outage that turned both probes into a 500, or stalled them until the
    connection timed out. Keep this above those, and below the CORS and security
    middleware so the responses keep their headers.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        probe_view = PROBE_VIEWS.get(request.path)
        if probe_view is not None:
            return probe_view(request)
        return self.get_response(request)
