from django.urls import include, path
from rest_framework.routers import DefaultRouter

from apps.core.views import TelemetryStreamExportView
from apps.monitoring.exporters.prometheus_exporter import metrics_view
from apps.monitoring.views import (
    BackupVerificationViewSet,
    CeleryStatsView,
    DLQListView,
    DLQPurgeView,
    DLQReplayView,
    TaskRunViewSet,
    TaskTypeStatsView,
    TriggerTaskView,
)

router = DefaultRouter()
router.register(r"backups", BackupVerificationViewSet, basename="backup-verification")
router.register(r"celery-task-runs", TaskRunViewSet, basename="celery-task-runs")

urlpatterns = [
    path("metrics/", metrics_view, name="prometheus-metrics"),
    path(
        "telemetry/export/",
        TelemetryStreamExportView.as_view(),
        name="monitoring-telemetry-export",
    ),
    path("celery-stats/", CeleryStatsView.as_view(), name="celery-stats"),
    path("celery-task-stats/", TaskTypeStatsView.as_view(), name="celery-task-stats"),
    path("celery-trigger-task/", TriggerTaskView.as_view(), name="celery-trigger-task"),
    path("dlq/", DLQListView.as_view(), name="admin-dlq-list"),
    path("dlq/<str:task_id>/replay/", DLQReplayView.as_view(), name="admin-dlq-replay"),
    path("dlq/<str:task_id>/purge/", DLQPurgeView.as_view(), name="admin-dlq-purge"),
    path("", include(router.urls)),
]
