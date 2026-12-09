from django.urls import path

from .views import (
    DbPoolStatusView,
    DLQListView,
    DLQPurgeView,
    DLQReplayView,
    I18nDetectView,
    I18nTelemetrySummaryView,
    I18nTelemetryView,
    PerformanceDashboardView,
)

urlpatterns = [
    path(
        "performance/", PerformanceDashboardView.as_view(), name="performance-dashboard"
    ),
    path("dlq/", DLQListView.as_view(), name="core-dlq-list"),
    path("dlq/<str:task_id>/replay/", DLQReplayView.as_view(), name="core-dlq-replay"),
    path("dlq/<str:task_id>/purge/", DLQPurgeView.as_view(), name="core-dlq-purge"),
    path("i18n/detect/", I18nDetectView.as_view(), name="i18n-detect"),
    path("i18n/telemetry/", I18nTelemetryView.as_view(), name="i18n-telemetry"),
    path(
        "i18n/telemetry/summary/",
        I18nTelemetrySummaryView.as_view(),
        name="i18n-telemetry-summary",
    ),
    path("pool", DbPoolStatusView.as_view(), name="db-pool-status"),
    path("pool/", DbPoolStatusView.as_view(), name="db-pool-status-slash"),
]
