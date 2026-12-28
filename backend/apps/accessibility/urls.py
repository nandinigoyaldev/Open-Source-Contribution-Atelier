from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import A11yIssueViewSet, UserA11yPreferencesView

router = DefaultRouter()
router.register(r"issues", A11yIssueViewSet, basename="a11y-issue")

urlpatterns = [
    path("preferences/", UserA11yPreferencesView.as_view(), name="a11y-preferences"),
    path("", include(router.urls)),
]
