import logging
import math
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any, Optional, Tuple, TypedDict

from django.conf import settings
from django.core.cache import cache
from rest_framework.exceptions import Throttled
from rest_framework.throttling import BaseThrottle, SimpleRateThrottle

logger = logging.getLogger(__name__)


def get_redis_connection():
    try:
        from django_redis import get_redis_connection as get_redis  # type: ignore

        return get_redis("default")
    except (ImportError, NotImplementedError):
        return None


def is_premium_user(user) -> bool:
    """
    Returns True if the user has premium status.
    Checks:
    1. Superuser / Staff / user.is_premium attribute
    2. user.tier attribute in ("premium", "pro", "enterprise")
    3. Active subscription in CustomerSubscription model
    """
    if not user or not user.is_authenticated:
        return False

    if (
        getattr(user, "is_superuser", False)
        or getattr(user, "is_staff", False)
        or getattr(user, "is_premium", False)
    ):
        return True

    tier = getattr(user, "tier", None)
    if tier and str(tier).lower() in ("premium", "pro", "enterprise"):
        return True

    try:
        from apps.billing.models import CustomerSubscription

        return CustomerSubscription.objects.filter(user=user, active=True).exists()
    except Exception:
        return False


class RateLimitState(TypedDict):
    """What a client needs to know about one limit that applied to a request."""

    limit: int
    remaining: int
    reset: int  # seconds until this limit next frees capacity


def _http_request(request):
    """DRF wraps the Django request; the middleware only sees the wrapped one."""
    return getattr(request, "_request", request)


def record_rate_limit_state(request, state: RateLimitState) -> None:
    """Remember a limit that applied to this request so the response can report it."""
    states = getattr(_http_request(request), "_throttle_states", None)
    if states is None:
        states = []
        _http_request(request)._throttle_states = states
    states.append(state)


def get_rate_limit_states(request) -> list[RateLimitState]:
    return list(getattr(_http_request(request), "_throttle_states", None) or [])


def most_restrictive(states) -> Optional[RateLimitState]:
    """
    Pick the limit a client should plan around: the one with the least
    capacity left. On a tie the one that resets last wins, so a client that
    waits for `reset` is never told to retry while another limit still blocks.
    """
    states = [s for s in states if s]
    if not states:
        return None
    return min(states, key=lambda s: (s["remaining"], -s["reset"], s["limit"]))


def set_rate_limit_headers(response, state: Optional[RateLimitState], now=None):
    """
    X-RateLimit-Limit: requests allowed in the window
    X-RateLimit-Remaining: requests left in it
    X-RateLimit-Reset: unix time (seconds) at which capacity is next freed
    """
    if not state:
        return
    now = time.time() if now is None else now
    response["X-RateLimit-Limit"] = str(state["limit"])
    response["X-RateLimit-Remaining"] = str(state["remaining"])
    response["X-RateLimit-Reset"] = str(int(now + state["reset"]))


def record_throttle_state(request, throttle, allowed: bool) -> None:
    """
    Snapshot a DRF throttle after allow_request() ran. Throttles that did not
    apply to the request (no rate, no cache key, anonymous-only for a signed in
    user, ...) never set up a window and are skipped.
    """
    if allowed and not getattr(throttle, "expose_rate_limit_state", True):
        return
    limit = getattr(throttle, "num_requests", None)
    duration = getattr(throttle, "duration", None)
    if not limit or not duration or getattr(throttle, "key", None) is None:
        return

    now = getattr(throttle, "now", None) or time.time()
    used = getattr(throttle, "rl_used", None)
    oldest = getattr(throttle, "rl_oldest", None)
    if used is None:
        history = getattr(throttle, "history", None)
        if history is None:
            return
        used = len(history)
        oldest = history[-1] if history else None

    remaining = 0 if not allowed else max(0, limit - used)
    reset = duration if oldest is None else oldest + duration - now
    record_rate_limit_state(
        request,
        {
            "limit": int(limit),
            "remaining": int(remaining),
            "reset": max(1, math.ceil(reset)),
        },
    )


class ThrottleStateMixin:
    """Put in front of a DRF throttle to report its state on the response."""

    def allow_request(self, request, view):
        try:
            allowed = super().allow_request(request, view)  # type: ignore[misc]
        except Throttled:
            record_throttle_state(request, self, False)
            raise
        record_throttle_state(request, self, allowed)
        return allowed


class SlidingWindowThrottle(SimpleRateThrottle):
    """
    Rate throttle using sliding window algorithm via Redis sorted sets.
    """

    num_requests: Optional[int] = None
    duration: Optional[int] = None
    oldest_score: Optional[float] = None

    def allow_request(self, request, view):
        try:
            allowed = self._check_request(request, view)
        except Throttled:
            # throttle_failure() may raise instead of returning False
            record_throttle_state(request, self, False)
            raise
        record_throttle_state(request, self, allowed)
        return allowed

    def _check_request(self, request, view):
        """
        Implement sliding window rate limiting.
        """
        self.rl_used = None
        self.rl_oldest = None
        if self.rate is None:
            return True

        self.key = self.get_cache_key(request, view)
        if self.key is None:
            return True

        self.history = []

        redis_client = get_redis_connection()
        if not redis_client:
            return super().allow_request(request, view)

        self.now = time.time()
        duration = self.duration if self.duration is not None else 3600
        num_requests = self.num_requests if self.num_requests is not None else 1000

        cutoff = self.now - duration
        member_id = f"{self.now}:{uuid.uuid4().hex}"

        try:
            pipeline = redis_client.pipeline()
            pipeline.zremrangebyscore(self.key, 0, cutoff)
            pipeline.zadd(self.key, {member_id: self.now})
            pipeline.zcard(self.key)
            pipeline.expire(self.key, duration)
            pipeline.zrange(self.key, 0, 0, withscores=True)
            results = pipeline.execute()

            count = results[2]
            self.rl_used = count
            if len(results) > 4 and results[4]:
                self.rl_oldest = results[4][0][1]

            if count > num_requests:
                redis_client.zrem(self.key, member_id)
                oldest = redis_client.zrange(self.key, 0, 0, withscores=True)
                if oldest:
                    self.oldest_score = oldest[0][1]
                else:
                    self.oldest_score = self.now
                self.rl_oldest = self.oldest_score
                return False

            return True
        except Exception as e:
            logger.error(f"Redis rate limiting failed: {e}")
            self.rl_used = None
            self.rl_oldest = None
            return super().allow_request(request, view)

    def wait(self):
        """
        Returns the recommended number of seconds to wait before the next request.
        """
        duration = self.duration if self.duration is not None else 3600
        if self.oldest_score is not None:
            wait_time = duration - (self.now - self.oldest_score)
            return max(1, int(wait_time))
        return super().wait()


class SlidingWindowAnonThrottle(SlidingWindowThrottle):
    scope = "anon"

    def get_cache_key(self, request, view):
        if request.user and request.user.is_authenticated:
            return None
        return self.cache_format % {
            "scope": self.scope,
            "ident": self.get_ident(request),
        }


class SlidingWindowUserThrottle(SlidingWindowThrottle):
    scope = "user"

    def allow_request(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return True

        if is_premium_user(request.user):
            self.scope = "premium"
        else:
            self.scope = "user"

        self.rate = self.get_rate()
        if self.rate:
            num_requests, duration = self.parse_rate(self.rate)
            self.num_requests = num_requests
            self.duration = duration

        return super().allow_request(request, view)

    def get_cache_key(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return None

        ident = getattr(request.user, "pk", getattr(request.user, "id", None))
        return self.cache_format % {"scope": self.scope, "ident": ident}


class SlidingWindowPremiumThrottle(SlidingWindowThrottle):
    scope = "premium"

    def get_cache_key(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return None
        ident = getattr(request.user, "pk", getattr(request.user, "id", None))
        return self.cache_format % {"scope": self.scope, "ident": ident}


class HeavyOperationThrottle(SlidingWindowThrottle):
    scope = "heavy_operation"

    def get_cache_key(self, request, view):
        if request.user and request.user.is_authenticated:
            ident = getattr(request.user, "pk", getattr(request.user, "id", None))
        else:
            ident = self.get_ident(request)
        return self.cache_format % {"scope": self.scope, "ident": ident}


class SlidingWindowScopedThrottle(SlidingWindowThrottle):
    scope_attr = "throttle_scope"

    def __init__(self):
        pass

    def allow_request(self, request, view):
        self.scope = getattr(view, self.scope_attr, None)
        if not self.scope:
            return True

        self.rate = self.get_rate()
        if not self.rate:
            return True

        num_requests, duration = self.parse_rate(self.rate)
        self.num_requests = num_requests
        self.duration = duration

        return super().allow_request(request, view)

    def get_cache_key(self, request, view):
        if request.user and request.user.is_authenticated:
            ident = getattr(request.user, "pk", getattr(request.user, "id", None))
        else:
            ident = self.get_ident(request)

        return self.cache_format % {"scope": self.scope, "ident": ident}


# ---------------------------------------------------------------------------
# Token-Bucket Burst Rate Limiter per Organization Tenant Tier
# ---------------------------------------------------------------------------

TIER_FREE = "free"
TIER_PRO = "pro"
TIER_ENTERPRISE = "enterprise"


@dataclass(frozen=True)
class TokenBucketConfig:
    """Configuration for a token-bucket rate limit tier."""

    tier: str
    capacity: int  # Maximum burst tokens
    rate_per_minute: int  # Sustained requests allowed per minute
    refill_rate: float  # Continuous refill rate in tokens per second

    @property
    def ttl_seconds(self) -> int:
        """Idle Redis key TTL: at least twice full refill time (minimum 120s)."""
        if self.refill_rate <= 0:
            return 300
        return max(120, int(math.ceil((self.capacity / self.refill_rate) * 2)))


DEFAULT_ORGANIZATION_TIER_CONFIGS: dict[str, TokenBucketConfig] = {
    TIER_FREE: TokenBucketConfig(
        tier=TIER_FREE,
        capacity=10,
        rate_per_minute=60,
        refill_rate=60.0 / 60.0,  # 1.0 token/sec
    ),
    TIER_PRO: TokenBucketConfig(
        tier=TIER_PRO,
        capacity=30,
        rate_per_minute=300,
        refill_rate=300.0 / 60.0,  # 5.0 tokens/sec
    ),
    TIER_ENTERPRISE: TokenBucketConfig(
        tier=TIER_ENTERPRISE,
        capacity=100,
        rate_per_minute=1200,
        refill_rate=1200.0 / 60.0,  # 20.0 tokens/sec
    ),
}

# Atomic Redis Lua script implementing a continuous-refill Token Bucket.
#
# KEYS[1]: bucket hash key storing `tokens` and `last_refill`
# ARGV[1]: capacity (burst limit)
# ARGV[2]: refill_rate (tokens per second)
# ARGV[3]: current timestamp in seconds (float)
# ARGV[4]: tokens requested (default 1)
# ARGV[5]: bucket key TTL in seconds
#
# Returns: {allowed (1|0), remaining_tokens_str, retry_after_str, time_to_full_str}
LUA_TOKEN_BUCKET_SCRIPT = """
local key = KEYS[1]
local capacity = tonumber(ARGV[1])
local refill_rate = tonumber(ARGV[2])
local now = tonumber(ARGV[3])
local requested = tonumber(ARGV[4])
local ttl = tonumber(ARGV[5])

local state = redis.call("HMGET", key, "tokens", "last_refill")
local tokens = tonumber(state[1])
local last_refill = tonumber(state[2])

if tokens == nil or last_refill == nil then
    tokens = capacity
    last_refill = now
else
    local elapsed = now - last_refill
    if elapsed > 0 then
        tokens = math.min(capacity, tokens + (elapsed * refill_rate))
    end
    last_refill = now
end

local allowed = 0
local retry_after = 0.0

if tokens >= requested then
    tokens = tokens - requested
    allowed = 1
else
    local deficit = requested - tokens
    if refill_rate > 0 then
        retry_after = deficit / refill_rate
    else
        retry_after = ttl
    end
end

local time_to_full = 0.0
if refill_rate > 0 and tokens < capacity then
    time_to_full = (capacity - tokens) / refill_rate
end

redis.call("HSET", key, "tokens", tostring(tokens), "last_refill", tostring(last_refill))
redis.call("EXPIRE", key, ttl)

return {allowed, tostring(tokens), tostring(retry_after), tostring(time_to_full)}
"""

_TOKEN_BUCKET_LUA_SHA: Optional[str] = None
_LOCAL_BUCKET_LOCK = threading.Lock()
_LOCAL_BUCKETS: dict[str, tuple[float, float]] = {}


@dataclass(frozen=True)
class TokenBucketResult:
    """Outcome of a single token consumption attempt."""

    allowed: bool
    tier: str
    limit: int
    remaining: int
    tokens: float
    reset_seconds: int
    retry_after: float
    refill_rate: float
    rate_per_minute: int
    backend: str = "redis"

    def to_rate_limit_state(self) -> RateLimitState:
        return {
            "limit": int(self.limit),
            "remaining": max(0, int(self.remaining)),
            "reset": max(0, int(self.reset_seconds)),
        }

    def to_headers(self, now: Optional[float] = None) -> dict[str, str]:
        ts = time.time() if now is None else now
        headers = {
            "X-RateLimit-Limit": str(self.limit),
            "X-RateLimit-Remaining": str(max(0, self.remaining)),
            "X-RateLimit-Reset": str(int(ts + max(0, self.reset_seconds))),
            "X-RateLimit-Tier": self.tier,
            "X-RateLimit-Policy": f"{self.limit};w=60;burst={self.limit};rate={self.rate_per_minute}/min",
        }
        if not self.allowed:
            headers["Retry-After"] = str(max(1, int(math.ceil(self.retry_after))))
        return headers


def get_tier_token_bucket_config(tier: Optional[str]) -> TokenBucketConfig:
    """
    Resolve ``TokenBucketConfig`` for a subscription tier name, honoring optional
    overrides in ``settings.ORGANIZATION_TOKEN_BUCKET_TIERS``.
    """
    normalized = (tier or TIER_FREE).strip().lower()
    if normalized == "premium":
        normalized = TIER_PRO
    if normalized not in DEFAULT_ORGANIZATION_TIER_CONFIGS:
        normalized = TIER_FREE

    base = DEFAULT_ORGANIZATION_TIER_CONFIGS[normalized]
    overrides = getattr(settings, "ORGANIZATION_TOKEN_BUCKET_TIERS", None)
    if not isinstance(overrides, dict):
        return base

    tier_override = overrides.get(normalized)
    if not isinstance(tier_override, dict):
        return base

    capacity = int(
        tier_override.get("capacity", tier_override.get("burst", base.capacity))
    )
    rate_per_minute = int(tier_override.get("rate_per_minute", base.rate_per_minute))
    refill_rate = float(tier_override.get("refill_rate", rate_per_minute / 60.0))
    return TokenBucketConfig(
        tier=normalized,
        capacity=max(1, capacity),
        rate_per_minute=max(1, rate_per_minute),
        refill_rate=max(0.001, refill_rate),
    )


def _normalize_tier_name(raw_tier: Any) -> Optional[str]:
    if not raw_tier:
        return None
    val = str(raw_tier).strip().lower()
    if "enterprise" in val:
        return TIER_ENTERPRISE
    if any(k in val for k in ("pro", "premium", "plus", "team", "business")):
        return TIER_PRO
    if val in ("free", "starter", "basic", "community"):
        return TIER_FREE
    return None


def resolve_organization_tier(
    request: Any = None, user: Any = None
) -> Tuple[Optional[int], str]:
    """
    Resolve ``(organization_id, subscription_tier)`` for the current request/user.

    Tier resolution order:
      1. Explicit tier on the resolved Organization (`subscription_tier` / `tier` / `plan`)
         or `organization.is_enterprise == True` -> ``enterprise``.
      2. Active ``CustomerSubscription`` linked to user (plan name matching tier).
      3. User attributes (`user.tier`, `user.is_premium`, `is_staff`, `is_superuser`).
      4. Default fallback -> ``free``.
    """
    if user is None and request is not None:
        user = getattr(request, "user", None)

    is_authenticated = bool(
        user is not None and getattr(user, "is_authenticated", False)
    )

    organization = getattr(request, "tenant", None) if request is not None else None
    if organization is None:
        try:
            from apps.core.tenant import get_current_tenant

            organization = get_current_tenant()
        except Exception:
            organization = None

    org_id: Optional[int] = getattr(organization, "id", None)
    if org_id is None:
        try:
            from apps.core.tenant import get_current_tenant_id

            org_id = get_current_tenant_id()
        except Exception:
            org_id = None

    if org_id is None and request is not None:
        org_id = getattr(request, "tenant_id", None)

    if org_id is None and is_authenticated:
        profile = getattr(user, "user_profile", None)
        if profile is not None:
            org_id = getattr(profile, "organization_id", None)

    if organization is None and org_id is not None:
        try:
            from apps.organizations.models import Organization

            organization = Organization.objects.filter(pk=org_id).first()
        except Exception:
            organization = None

    if organization is None and is_authenticated:
        try:
            from apps.organizations.models import OrganizationMembership

            membership = (
                OrganizationMembership.objects.select_related("organization")
                .filter(user=user)
                .order_by("-joined_at")
                .first()
            )
            if membership and membership.organization:
                organization = membership.organization
                org_id = organization.id
        except Exception:
            pass

    # 1. Inspect resolved Organization object
    if organization is not None:
        if getattr(organization, "is_enterprise", False):
            return org_id, TIER_ENTERPRISE
        for attr in ("subscription_tier", "tier", "plan"):
            normalized = _normalize_tier_name(getattr(organization, attr, None))
            if normalized:
                return org_id, normalized

    # 2. Check active CustomerSubscription
    if is_authenticated:
        try:
            from apps.billing.models import CustomerSubscription

            sub = (
                CustomerSubscription.objects.select_related("plan")
                .filter(user=user, active=True)
                .first()
            )
            if sub is not None:
                plan_name = getattr(getattr(sub, "plan", None), "name", None)
                normalized = _normalize_tier_name(plan_name)
                return org_id, (normalized or TIER_PRO)
        except Exception:
            pass

        # 3. User-level tier or flags
        user_tier = _normalize_tier_name(getattr(user, "tier", None))
        if user_tier:
            return org_id, user_tier
        if (
            getattr(user, "is_premium", False)
            or getattr(user, "is_superuser", False)
            or getattr(user, "is_staff", False)
        ):
            return org_id, TIER_PRO

    return org_id, TIER_FREE


class RedisTokenBucket:
    """
    Atomic Redis-backed Token Bucket rate limiter with continuous refill.

    Uses Redis Lua scripting (``EVALSHA`` with ``SCRIPT LOAD`` fallback) to update
    token balance and consume tokens atomically across distributed workers, with a
    thread-safe in-memory fallback when Redis is unavailable.
    """

    def __init__(
        self,
        key: str,
        capacity: int,
        refill_rate: float,
        *,
        tier: str = TIER_FREE,
        rate_per_minute: Optional[int] = None,
        redis_client: Any = None,
    ):
        self.key = key
        self.capacity = max(1, int(capacity))
        self.refill_rate = max(0.001, float(refill_rate))
        self.tier = tier
        self.rate_per_minute = (
            int(rate_per_minute)
            if rate_per_minute is not None
            else max(1, int(round(self.refill_rate * 60)))
        )
        self.ttl = max(120, int(math.ceil((self.capacity / self.refill_rate) * 2)))
        self._explicit_redis_client = redis_client

    @classmethod
    def for_tier(
        cls,
        key: str,
        tier: str,
        *,
        redis_client: Any = None,
    ) -> "RedisTokenBucket":
        cfg = get_tier_token_bucket_config(tier)
        return cls(
            key=key,
            capacity=cfg.capacity,
            refill_rate=cfg.refill_rate,
            tier=cfg.tier,
            rate_per_minute=cfg.rate_per_minute,
            redis_client=redis_client,
        )

    def _get_redis_client(self) -> Any:
        if self._explicit_redis_client is not None:
            return self._explicit_redis_client

        client = get_redis_connection()
        if client is not None:
            return client

        backend = getattr(settings, "RATE_LIMIT_BACKEND", "local").lower()
        if backend == "redis":
            try:
                import redis

                redis_url = getattr(settings, "REDIS_URL", None) or getattr(
                    settings, "RATE_LIMIT_REDIS_URL", None
                )
                if redis_url:
                    return redis.from_url(
                        redis_url,
                        socket_connect_timeout=0.2,
                        socket_timeout=0.2,
                        decode_responses=True,
                    )
            except Exception as exc:
                logger.debug("Direct redis client fallback unavailable: %s", exc)
        return None

    def consume(
        self, tokens_requested: int = 1, now: Optional[float] = None
    ) -> TokenBucketResult:
        """
        Atomically attempt to consume ``tokens_requested`` tokens from the bucket.
        """
        now_ts = time.time() if now is None else float(now)
        requested = max(1, int(tokens_requested))
        client = self._get_redis_client()

        if client is not None:
            try:
                return self._consume_redis(client, requested, now_ts)
            except Exception as exc:
                logger.warning(
                    "Token bucket Redis execution failed for key=%s, using local fallback: %s",
                    self.key,
                    exc,
                )

        return self._consume_local(requested, now_ts)

    def _consume_redis(
        self, redis_client: Any, requested: int, now_ts: float
    ) -> TokenBucketResult:
        global _TOKEN_BUCKET_LUA_SHA

        if _TOKEN_BUCKET_LUA_SHA is None:
            _TOKEN_BUCKET_LUA_SHA = redis_client.script_load(LUA_TOKEN_BUCKET_SCRIPT)

        try:
            raw = redis_client.evalsha(
                _TOKEN_BUCKET_LUA_SHA,
                1,
                self.key,
                self.capacity,
                self.refill_rate,
                now_ts,
                requested,
                self.ttl,
            )
        except Exception:
            _TOKEN_BUCKET_LUA_SHA = redis_client.script_load(LUA_TOKEN_BUCKET_SCRIPT)
            raw = redis_client.evalsha(
                _TOKEN_BUCKET_LUA_SHA,
                1,
                self.key,
                self.capacity,
                self.refill_rate,
                now_ts,
                requested,
                self.ttl,
            )

        allowed = bool(int(raw[0]))
        remaining_tokens = float(raw[1])
        retry_after = float(raw[2])
        time_to_full = float(raw[3])

        return self._build_result(
            allowed=allowed,
            tokens=remaining_tokens,
            retry_after=retry_after,
            time_to_full=time_to_full,
            backend="redis",
        )

    def _consume_local(self, requested: int, now_ts: float) -> TokenBucketResult:
        """Thread-safe local fallback when Redis is unreachable."""
        with _LOCAL_BUCKET_LOCK:
            state = _LOCAL_BUCKETS.get(self.key)
            if state is None:
                tokens = float(self.capacity)
                last_refill = now_ts
            else:
                prev_tokens, last_refill = state
                elapsed = max(0.0, now_ts - last_refill)
                tokens = min(
                    float(self.capacity), prev_tokens + elapsed * self.refill_rate
                )
                last_refill = now_ts

            if tokens >= requested:
                tokens -= requested
                allowed = True
                retry_after = 0.0
            else:
                allowed = False
                deficit = requested - tokens
                retry_after = (
                    deficit / self.refill_rate
                    if self.refill_rate > 0
                    else float(self.ttl)
                )

            time_to_full = (
                (self.capacity - tokens) / self.refill_rate
                if self.refill_rate > 0 and tokens < self.capacity
                else 0.0
            )
            _LOCAL_BUCKETS[self.key] = (tokens, last_refill)

        return self._build_result(
            allowed=allowed,
            tokens=tokens,
            retry_after=retry_after,
            time_to_full=time_to_full,
            backend="local",
        )

    def _build_result(
        self,
        *,
        allowed: bool,
        tokens: float,
        retry_after: float,
        time_to_full: float,
        backend: str,
    ) -> TokenBucketResult:
        remaining_int = max(0, int(math.floor(tokens)))
        if not allowed:
            reset_seconds = max(1, int(math.ceil(retry_after)))
        elif tokens < self.capacity:
            reset_seconds = max(1, int(math.ceil(time_to_full)))
        else:
            reset_seconds = 0

        return TokenBucketResult(
            allowed=allowed,
            tier=self.tier,
            limit=self.capacity,
            remaining=remaining_int if allowed else 0,
            tokens=tokens,
            reset_seconds=reset_seconds,
            retry_after=retry_after,
            refill_rate=self.refill_rate,
            rate_per_minute=self.rate_per_minute,
            backend=backend,
        )


class OrganizationTierTokenBucketThrottle(BaseThrottle):
    """
    DRF throttle implementing a Redis-backed Token Bucket per organization tenant tier:

      * Free:       60 req/min  (1.0/sec), burst capacity 10
      * Pro:        300 req/min (5.0/sec), burst capacity 30
      * Enterprise: 1200 req/min (20.0/sec), burst capacity 100

    Records ``RateLimitState`` so standard RFC 6585 headers (``X-RateLimit-Limit``,
    ``X-RateLimit-Remaining``, ``X-RateLimit-Reset``) are emitted on both 2xx and 429
    responses.
    """

    scope = "tenant_token_bucket"
    cache_format = "tb:%(scope)s:%(ident)s:%(tier)s"
    tokens_per_request = 1

    def __init__(self):
        self.last_result: Optional[TokenBucketResult] = None
        self.now: Optional[float] = None

    def get_cache_key(self, request, view=None) -> Tuple[Optional[str], str]:
        """
        Return ``(redis_key, tier)`` scoped to the user's organization tenant when
        available, falling back to user ID or client IP.
        """
        org_id, tier = resolve_organization_tier(request)
        user = getattr(request, "user", None)

        if org_id is not None:
            ident = f"org:{org_id}"
        elif user is not None and getattr(user, "is_authenticated", False):
            ident = f"user:{getattr(user, 'pk', getattr(user, 'id', 'unknown'))}"
        else:
            ident = f"ip:{self.get_ident(request)}"

        key = self.cache_format % {
            "scope": self.scope,
            "ident": ident,
            "tier": tier,
        }
        return key, tier

    def allow_request(self, request, view) -> bool:
        key, tier = self.get_cache_key(request, view)
        if not key:
            return True

        self.now = time.time()
        bucket = RedisTokenBucket.for_tier(key=key, tier=tier)
        result = bucket.consume(tokens_requested=self.tokens_per_request, now=self.now)
        self.last_result = result

        record_rate_limit_state(request, result.to_rate_limit_state())
        _http_request(request)._token_bucket_result = result
        return result.allowed

    def wait(self) -> Optional[float]:
        if self.last_result is not None and not self.last_result.allowed:
            return max(1.0, float(self.last_result.retry_after))
        return None


TenantTokenBucketThrottle = OrganizationTierTokenBucketThrottle
