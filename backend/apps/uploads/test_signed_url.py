from .signed_url import is_signed_url_expired, issue_signed_upload_url


def test_issue_signed_upload_url_contains_expiry():
    payload = issue_signed_upload_url("avatars/u1.png", ttl_seconds=60, now=1000)
    assert "expires=1060" in payload["upload_url"]
    assert payload["expires_at"] == 1060
    assert is_signed_url_expired(payload["expires_at"], now=1000) is False


def test_is_signed_url_expired_respects_clock_skew():
    assert is_signed_url_expired(1060, now=1055, skew_seconds=5) is True
    assert is_signed_url_expired(1060, now=1050, skew_seconds=5) is False
