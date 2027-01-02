from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from html import escape
from typing import Callable, Optional

GENERIC_LOGIN_ERROR = (
    "Invalid email or password. Please check your credentials and try again."
)
DEFAULT_LOCKOUT_MINUTES = 15


@dataclass
class LockoutState:
    failed_attempts: int = 0
    locked_until: Optional[datetime] = None
    notification_sent: bool = False


def render_lockout_email_html(
    user_name: str, unlock_time: datetime, reset_url: str
) -> str:
    """Render the lockout notification HTML with unlock time, reset link, and guidance."""
    safe_name = escape(user_name)
    safe_unlock = escape(
        unlock_time.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    )
    safe_url = escape(reset_url)
    return (
        f"<h2>Security Alert: Your Account Has Been Temporarily Locked</h2>"
        f"<p>Hi {safe_name},</p>"
        f"<p>Your account is temporarily locked until <strong>{safe_unlock}</strong> "
        f"due to repeated failed sign-in attempts.</p>"
        f'<p>Reset your password: <a href="{safe_url}">{safe_url}</a></p>'
        f"<p><strong>Did not attempt this login?</strong> Someone else may be trying "
        f"to access your account. Please reset your password immediately.</p>"
    )


def record_failed_login(
    state: LockoutState,
    user_email: str,
    user_name: str,
    reset_url: str,
    send_email: Callable[[str, str, str], None],
    max_attempts: int = 5,
    lockout_minutes: int = DEFAULT_LOCKOUT_MINUTES,
    now: Optional[datetime] = None,
) -> dict:
    """
    Record a failed login attempt.
    - Sends the lockout email at most once per lockout window.
    - Always returns a generic error message to prevent account enumeration.
    """
    current_time = now or datetime.now(timezone.utc)
    state.failed_attempts += 1

    # If already locked during an active window, do not re-send email
    if state.locked_until and current_time < state.locked_until:
        return {"message": GENERIC_LOGIN_ERROR, "status": 401}

    if state.failed_attempts >= max_attempts:
        if not state.notification_sent:
            state.locked_until = current_time + timedelta(minutes=lockout_minutes)
            state.notification_sent = True
            subject = "Security alert: Your account has been temporarily locked"
            html_body = render_lockout_email_html(
                user_name, state.locked_until, reset_url
            )
            send_email(user_email, subject, html_body)

    return {"message": GENERIC_LOGIN_ERROR, "status": 401}
