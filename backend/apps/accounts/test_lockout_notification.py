from datetime import datetime, timezone

from .lockout_notification import (
    GENERIC_LOGIN_ERROR,
    LockoutState,
    record_failed_login,
    render_lockout_email_html,
)


def test_email_sent_once_per_lockout_and_response_is_generic():
    sent = []
    state = LockoutState()
    now = datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc)

    def fake_send(to_email, subject, body):
        sent.append((to_email, subject, body))

    for _ in range(7):
        res = record_failed_login(
            state=state,
            user_email="learner@example.com",
            user_name="Soham",
            reset_url="https://example.com/reset-password?token=abc",
            send_email=fake_send,
            max_attempts=5,
            lockout_minutes=15,
            now=now,
        )
        assert res["status"] == 401
        assert res["message"] == GENERIC_LOGIN_ERROR
        assert "lock" not in res["message"].lower()

    assert len(sent) == 1
    to_email, _, body = sent[0]
    assert to_email == "learner@example.com"
    assert "2026-12-19 10:15 UTC" in body
    assert "https://example.com/reset-password?token=abc" in body


def test_lockout_email_template_rendering():
    unlock_time = datetime(2026, 12, 19, 12, 30, tzinfo=timezone.utc)
    html = render_lockout_email_html(
        user_name="Soham",
        unlock_time=unlock_time,
        reset_url="https://example.com/reset",
    )
    assert "Soham" in html
    assert "2026-12-19 12:30 UTC" in html
    assert "https://example.com/reset" in html
    assert "Did not attempt this login?" in html
