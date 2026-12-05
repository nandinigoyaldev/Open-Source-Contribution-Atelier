import logging
import re

from apps.core.middleware.request_id import get_request_id, get_user_id
from apps.core.middleware.request_logging_context import get_request_log_context
from apps.core.tenant import get_current_tenant_id


class RequestIdFilter(logging.Filter):
    """
    Logging filter that injects available request context into log records.
    """

    def filter(self, record):
        context = get_request_log_context()
        fallbacks = {
            "request_id": get_request_id,
            "user_id": get_user_id,
            "org_id": get_current_tenant_id,
            "route": lambda: None,
        }
        for field, fallback in fallbacks.items():
            value = getattr(record, field, None)
            if value in (None, "", "-"):
                value = context.get(field)
            if value in (None, "", "-"):
                value = fallback()
            if value in (None, ""):
                value = "-" if field == "request_id" else None
            setattr(record, field, value)
        return True


class SensitiveDataFilter(logging.Filter):
    """
    Logging filter that scrubs passwords, Bearer tokens, and secrets from log messages.
    """

    SENSITIVE_PATTERNS = [
        (
            re.compile(
                r'(password|secret|token|api_key|access_token)=["\']?[^\s"\'&]+["\']?',
                re.IGNORECASE,
            ),
            r"\1=[REDACTED]",
        ),
        (
            re.compile(r"Bearer\s+[A-Za-z0-9\-\._~\+\/]+=*", re.IGNORECASE),
            r"Bearer [REDACTED]",
        ),
    ]

    def filter(self, record):
        if isinstance(record.msg, str):
            for pattern, replacement in self.SENSITIVE_PATTERNS:
                record.msg = pattern.sub(replacement, record.msg)
        return True
