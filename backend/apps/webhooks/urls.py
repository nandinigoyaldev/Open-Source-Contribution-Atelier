from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AdminWebhookReplayView,
    GitHubWebhookView,
    TestWebhookView,
    WebhookDeliveryViewSet,
    WebhookEndpointViewSet,
)

router = DefaultRouter()
router.register(r"endpoints", WebhookEndpointViewSet, basename="webhook-endpoint")
router.register(r"deliveries", WebhookDeliveryViewSet, basename="webhook-delivery")

urlpatterns = [
    path("github", GitHubWebhookView.as_view(), name="github-webhook-no-slash"),
    path("github/", GitHubWebhookView.as_view(), name="github-webhook"),
    path("test", TestWebhookView.as_view(), name="webhook-test-direct"),
    path("test/", TestWebhookView.as_view(), name="webhook-test-direct-slash"),
    path(
        "admin/replay/", AdminWebhookReplayView.as_view(), name="webhook-admin-replay"
    ),
    path("", include(router.urls)),
]
