import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from .models import UserA11yPreferences

User = get_user_model()


@pytest.mark.django_db
def test_get_default_a11y_preferences():
    user = User.objects.create_user(username="a11y_user", password="password123")
    client = APIClient()
    client.force_authenticate(user=user)
    res = client.get("/api/accessibility/preferences/")
    assert res.status_code == 200
    assert res.data["reducedMotion"] is False
    assert res.data["largerText"] is False
    assert res.data["highContrast"] is False


@pytest.mark.django_db
def test_patch_and_restore_a11y_preferences():
    user = User.objects.create_user(username="a11y_user2", password="password123")
    client = APIClient()
    client.force_authenticate(user=user)
    res = client.patch(
        "/api/accessibility/preferences/",
        {"reducedMotion": True, "largerText": True, "highContrast": True},
        format="json",
    )
    assert res.status_code == 200
    prefs = UserA11yPreferences.objects.get(user=user)
    assert prefs.reduced_motion is True
    assert prefs.larger_text is True
    assert prefs.high_contrast is True
