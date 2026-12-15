"""Tests for rejecting reuse of recent passwords on password reset."""

from typing import Any
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.deletion_service import execute_account_deletion
from apps.accounts.models import PasswordHistory
from apps.accounts.services import (
    create_password_reset_token,
    redeem_password_reset_token,
)

User: Any = get_user_model()
CONFIRM_URL = "/api/auth/password-reset/confirm/"


@pytest.fixture(autouse=True)
def clean_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def user(db) -> Any:
    return User._default_manager.create_user(
        username="history_user",
        email="history_user@example.com",
        password="InitialPassword1!",
    )


def _issue_raw_token(user: Any) -> str:
    reset_token = create_password_reset_token(user)
    return str(reset_token.token)


@pytest.mark.django_db
def test_rejects_current_and_last_three_passwords(user):
    passwords = [
        "InitialPassword1!",
        "SecondPassword2!",
        "ThirdPassword3!",
        "FourthPassword4!",
    ]

    for pwd in passwords[1:]:
        ok, err = redeem_password_reset_token(_issue_raw_token(user), pwd)
        assert ok is True
        assert err is None

    # History retains at most the 3 previous passwords
    assert PasswordHistory.objects.filter(user=user).count() == 3

    # Attempting to reuse current or any of the last 3 passwords fails via API
    for idx, reused in enumerate(passwords):
        client = APIClient()
        client.defaults["REMOTE_ADDR"] = f"203.0.113.{10 + idx}"
        token = _issue_raw_token(user)
        resp = client.post(
            CONFIRM_URL,
            {"token": token, "new_password": reused},
            format="json",
        )
        assert resp.status_code == status.HTTP_400_BAD_REQUEST
        assert resp.data["error"] == "password_reused"
        assert "last 3 passwords" in resp.data["message"]
        assert "pbkdf2_" not in resp.data["message"]


@pytest.mark.django_db
def test_accepts_old_password_after_enough_changes(user):
    initial = "InitialPassword1!"
    for idx in range(1, 5):
        ok, err = redeem_password_reset_token(
            _issue_raw_token(user), f"RotatedPassword{idx}!"
        )
        assert ok is True
        assert err is None

    # After 4 rotations, the initial password is no longer in the last 3 hashes
    ok, err = redeem_password_reset_token(_issue_raw_token(user), initial)
    assert ok is True
    assert err is None


@pytest.mark.django_db
def test_password_history_cleared_on_account_deletion(user):
    ok, _ = redeem_password_reset_token(_issue_raw_token(user), "RotatedPassword99!")
    assert ok is True
    assert PasswordHistory.objects.filter(user=user).count() == 1

    user_id = user.id
    with patch.object(type(user), "delete"):
        execute_account_deletion(user)
    assert PasswordHistory.objects.filter(user_id=user_id).count() == 0


@pytest.mark.django_db
def test_password_history_migration_applies_cleanly():
    executor = MigrationExecutor(connection)
    targets = [("accounts", "0035_passwordhistory")]
    executor.migrate(targets)
    assert "accounts_passwordhistory" in connection.introspection.table_names()
