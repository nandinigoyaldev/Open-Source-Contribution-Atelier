import time
from dataclasses import dataclass, field
from typing import Dict, Optional, Tuple

DEFAULT_TIER_LIMITS: Dict[str, int] = {
    "free": 100,
    "pro": 1000,
    "enterprise": 10000,
}

DEFAULT_WINDOW_SECONDS = 3600  # 1-hour billing window default


@dataclass
class QuotaDecision:
    allowed: bool
    limit: int
    remaining: int
    reset_at: int
    retry_after: Optional[int] = None

    def to_headers(self) -> Dict[str, str]:
        headers = {
            "X-RateLimit-Limit": str(self.limit),
            "X-RateLimit-Remaining": str(max(0, self.remaining)),
            "X-RateLimit-Reset": str(self.reset_at),
        }
        if not self.allowed and self.retry_after is not None:
            headers["Retry-After"] = str(max(1, self.retry_after))
        return headers


@dataclass
class OrgQuotaStore:
    """In-memory / cache-backed per-org, per-window request counter."""

    tier_limits: Dict[str, int] = field(
        default_factory=lambda: dict(DEFAULT_TIER_LIMITS)
    )
    window_seconds: int = DEFAULT_WINDOW_SECONDS
    _counts: Dict[Tuple[str, int], int] = field(default_factory=dict)

    def _window_bounds(self, now: Optional[float] = None) -> Tuple[int, int]:
        ts = int(now if now is not None else time.time())
        window_id = ts // self.window_seconds
        reset_at = (window_id + 1) * self.window_seconds
        return window_id, reset_at

    def get_limit_for_tier(self, tier: str) -> int:
        return self.tier_limits.get(tier.lower(), self.tier_limits["free"])

    def check_and_increment(
        self,
        org_id: str,
        tier: str = "free",
        now: Optional[float] = None,
    ) -> QuotaDecision:
        ts = int(now if now is not None else time.time())
        window_id, reset_at = self._window_bounds(ts)
        limit = self.get_limit_for_tier(tier)
        key = (org_id, window_id)
        current = self._counts.get(key, 0)

        if current >= limit:
            return QuotaDecision(
                allowed=False,
                limit=limit,
                remaining=0,
                reset_at=reset_at,
                retry_after=max(1, reset_at - ts),
            )

        new_count = current + 1
        self._counts[key] = new_count
        return QuotaDecision(
            allowed=True,
            limit=limit,
            remaining=limit - new_count,
            reset_at=reset_at,
        )


def build_quota_response_payload(
    decision: QuotaDecision,
) -> Tuple[int, dict, Dict[str, str]]:
    """Return (status_code, body, headers) suitable for DRF / Django middleware."""
    headers = decision.to_headers()
    if decision.allowed:
        return 200, {"ok": True}, headers
    return (
        429,
        {
            "detail": "Organization API rate limit exceeded.",
            "retry_after": decision.retry_after,
        },
        headers,
    )
