import logging
import threading
import time
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from typing import Dict, Optional

from django.conf import settings
from django.core.cache import cache
from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from apps.core.throttling import (
    ThrottleStateMixin,
    get_redis_connection,
    is_premium_user,
)

from .token_budget import SCOPE_ORGANIZATION, BudgetStatus

logger = logging.getLogger(__name__)


class AiTutorRateThrottle(ThrottleStateMixin, UserRateThrottle):
    """Limit AI Tutor queries to protect the upstream AI token budget."""

    scope = "ai_tutor"

    def get_rate(self):
        from django.conf import settings

        rates = getattr(settings, "REST_FRAMEWORK", {}).get(
            "DEFAULT_THROTTLE_RATES", {}
        )
        return rates.get(self.scope)

    def allow_request(self, request, view):
        self.rate = self.get_rate()
        self.num_requests, self.duration = self.parse_rate(self.rate)
        return super().allow_request(request, view)


# ------------------------------------------------------------ daily token budget
# The request throttle above counts requests. The daily token budget counts what
# those requests cost; see token_budget.py.

TOKEN_BUDGET_LIMIT_HEADER = "X-AI-Token-Budget-Limit"
TOKEN_BUDGET_REMAINING_HEADER = "X-AI-Token-Budget-Remaining"
TOKEN_BUDGET_RESET_HEADER = "X-AI-Token-Budget-Reset"
TOKEN_BUDGET_SCOPE_HEADER = "X-AI-Token-Budget-Scope"
TOKEN_BUDGET_WARNING_HEADER = "X-AI-Token-Budget-Warning"

TOKEN_BUDGET_HEADERS = [
    TOKEN_BUDGET_LIMIT_HEADER,
    TOKEN_BUDGET_REMAINING_HEADER,
    TOKEN_BUDGET_RESET_HEADER,
    TOKEN_BUDGET_SCOPE_HEADER,
    TOKEN_BUDGET_WARNING_HEADER,
]


def token_budget_headers(budget: BudgetStatus) -> Dict[str, str]:
    headers = {
        TOKEN_BUDGET_LIMIT_HEADER: str(budget.limit),
        TOKEN_BUDGET_REMAINING_HEADER: str(budget.remaining),
        # Unix time, like X-RateLimit-Reset
        TOKEN_BUDGET_RESET_HEADER: str(int(budget.reset_at.timestamp())),
        TOKEN_BUDGET_SCOPE_HEADER: budget.scope,
    }
    if budget.warning:
        headers[TOKEN_BUDGET_WARNING_HEADER] = (
            f"{budget.percent_used}% of the daily AI tutor token budget used"
        )
    return headers


def add_token_budget_headers(response, budget: Optional[BudgetStatus]):
    if budget is not None:
        for name, value in token_budget_headers(budget).items():
            response[name] = value
    return response


def token_budget_exceeded_response(budget: BudgetStatus, now=None) -> Response:
    """429 for a user (or organization) that used up today's token budget."""
    retry_after = budget.retry_after_seconds(now)
    if budget.scope == SCOPE_ORGANIZATION:
        message = "Your organization has used today's shared AI tutor token budget."
    else:
        message = "You have used today's AI tutor token budget."
    data = {
        "error": "ai_token_budget_exhausted",
        "code": "ai_token_budget_exhausted",
        "message": f"{message} It resets at midnight UTC.",
        "limit": budget.limit,
        "used": budget.used,
        "remaining": 0,
        "tier": budget.tier,
        "scope": budget.scope,
        "reset_at": budget.reset_at.astimezone(dt_timezone.utc)
        .isoformat()
        .replace("+00:00", "Z"),
        "retry_after": retry_after,
    }
    response = Response(data, status=status.HTTP_429_TOO_MANY_REQUESTS)
    response["Retry-After"] = str(retry_after)
    return add_token_budget_headers(response, budget)


# ------------------------------------------------------------ daily message quota

MESSAGE_QUOTA_LIMIT_HEADER = "X-AI-Message-Quota-Limit"
MESSAGE_QUOTA_REMAINING_HEADER = "X-AI-Message-Quota-Remaining"
MESSAGE_QUOTA_RESET_HEADER = "X-AI-Message-Quota-Reset"

# Atomic Redis Lua script for daily message quota:
# KEYS[1]: quota key (e.g. ai_tutor:msg_quota:2026-12-25:<user_id>)
# ARGV[1]: daily limit
# ARGV[2]: ttl in seconds until midnight UTC
# Returns: {allowed (1|0), current_count}
_LUA_DAILY_QUOTA_SCRIPT = """
local key = KEYS[1]
local limit = tonumber(ARGV[1])
local ttl = tonumber(ARGV[2])

local current = tonumber(redis.call("GET", key) or "0")
if current >= limit then
    return {0, current}
end

local updated = redis.call("INCR", key)
if updated == 1 then
    redis.call("EXPIRE", key, ttl)
end
return {1, updated}
"""
_LUA_DAILY_QUOTA_SHA: Optional[str] = None
_LOCAL_QUOTA_LOCK = threading.Lock()


class DailyMessageQuotaResult:
    """Snapshot of a user's atomic daily AI tutor message quota check."""

    def __init__(
        self,
        *,
        allowed: bool,
        limit: int,
        used: int,
        remaining: int,
        reset_at: datetime,
        retry_after: int,
        tier: str,
    ):
        self.allowed = allowed
        self.limit = limit
        self.used = used
        self.remaining = remaining
        self.reset_at = reset_at
        self.retry_after = retry_after
        self.tier = tier


def _next_midnight_utc(
    now: Optional[datetime] = None,
) -> tuple[datetime, datetime, int]:
    cur = (now or datetime.now(dt_timezone.utc)).astimezone(dt_timezone.utc)
    tomorrow = (cur + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    ttl = max(1, int((tomorrow - cur).total_seconds()))
    return cur, tomorrow, ttl


def get_daily_message_limit(user) -> tuple[int, str]:
    if is_premium_user(user):
        return (
            int(getattr(settings, "AI_TUTOR_PREMIUM_DAILY_MESSAGES", 250)),
            "premium",
        )
    return int(getattr(settings, "AI_TUTOR_FREE_DAILY_MESSAGES", 50)), "free"


def consume_daily_message_quota(
    user, now: Optional[datetime] = None
) -> DailyMessageQuotaResult:
    """
    Atomically check and consume 1 message from the user's daily AI tutor quota.

    Uses Redis Lua scripting when Redis is available, and a thread-safe locked
    cache fallback otherwise so concurrent boundary requests cannot overrun.
    """
    global _LUA_DAILY_QUOTA_SHA

    cur, reset_at, ttl = _next_midnight_utc(now)
    limit, tier = get_daily_message_limit(user)
    user_id = getattr(user, "pk", getattr(user, "id", "anon"))
    key = f"ai_tutor:msg_quota:{cur.strftime('%Y-%m-%d')}:{user_id}"

    redis_client = get_redis_connection()
    if redis_client is not None:
        try:
            if _LUA_DAILY_QUOTA_SHA is None:
                _LUA_DAILY_QUOTA_SHA = redis_client.script_load(_LUA_DAILY_QUOTA_SCRIPT)
            try:
                res = redis_client.evalsha(_LUA_DAILY_QUOTA_SHA, 1, key, limit, ttl)
            except Exception:
                _LUA_DAILY_QUOTA_SHA = redis_client.script_load(_LUA_DAILY_QUOTA_SCRIPT)
                res = redis_client.evalsha(_LUA_DAILY_QUOTA_SHA, 1, key, limit, ttl)

            allowed = bool(int(res[0]))
            used = int(res[1])
            remaining = max(0, limit - used) if allowed else 0
            return DailyMessageQuotaResult(
                allowed=allowed,
                limit=limit,
                used=used,
                remaining=remaining,
                reset_at=reset_at,
                retry_after=ttl,
                tier=tier,
            )
        except Exception as exc:
            logger.warning(
                "AI tutor daily quota Redis Lua failed, using locked cache fallback: %s",
                exc,
            )

    with _LOCAL_QUOTA_LOCK:
        current = int(cache.get(key, 0) or 0)
        if current >= limit:
            return DailyMessageQuotaResult(
                allowed=False,
                limit=limit,
                used=current,
                remaining=0,
                reset_at=reset_at,
                retry_after=ttl,
                tier=tier,
            )
        updated = current + 1
        cache.set(key, updated, timeout=ttl)
        return DailyMessageQuotaResult(
            allowed=True,
            limit=limit,
            used=updated,
            remaining=max(0, limit - updated),
            reset_at=reset_at,
            retry_after=ttl,
            tier=tier,
        )


def add_message_quota_headers(response, quota: Optional[DailyMessageQuotaResult]):
    if quota is not None:
        response[MESSAGE_QUOTA_LIMIT_HEADER] = str(quota.limit)
        response[MESSAGE_QUOTA_REMAINING_HEADER] = str(quota.remaining)
        response[MESSAGE_QUOTA_RESET_HEADER] = str(int(quota.reset_at.timestamp()))
    return response


def message_quota_exceeded_response(quota: DailyMessageQuotaResult) -> Response:
    """Return HTTP 429 with clear message, remaining=0, and reset time."""
    data = {
        "error": "ai_message_quota_exceeded",
        "code": "ai_message_quota_exceeded",
        "message": (
            f"You have reached your daily AI tutor message quota ({quota.limit} messages). "
            "It resets at midnight UTC."
        ),
        "limit": quota.limit,
        "used": quota.used,
        "remaining": 0,
        "tier": quota.tier,
        "reset_at": quota.reset_at.isoformat().replace("+00:00", "Z"),
        "retry_after": quota.retry_after,
    }
    response = Response(data, status=status.HTTP_429_TOO_MANY_REQUESTS)
    response["Retry-After"] = str(quota.retry_after)
    return add_message_quota_headers(response, quota)
