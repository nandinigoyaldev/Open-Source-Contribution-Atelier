import time
from typing import Any, Callable, Dict, Optional

DEFAULT_HEARTBEAT_KEY = "celery:worker:heartbeat"
DEFAULT_HEARTBEAT_TTL_SECONDS = 120
DEFAULT_STALE_THRESHOLD_SECONDS = 90


def publish_worker_heartbeat(
    cache_set: Callable[[str, float, int], Any],
    *,
    key: str = DEFAULT_HEARTBEAT_KEY,
    ttl_seconds: int = DEFAULT_HEARTBEAT_TTL_SECONDS,
    now: Optional[float] = None,
) -> float:
    """Publish the current Unix timestamp with a short TTL for worker liveness tracking."""
    ts = float(now if now is not None else time.time())
    cache_set(key, ts, ttl_seconds)
    return ts


def check_worker_health(
    cache_get: Callable[[str], Optional[float]],
    *,
    key: str = DEFAULT_HEARTBEAT_KEY,
    stale_after_seconds: int = DEFAULT_STALE_THRESHOLD_SECONDS,
    now: Optional[float] = None,
) -> Dict[str, Any]:
    """Evaluate Celery worker liveness and return status (ok | stale | missing) plus last-seen age."""
    last_seen = cache_get(key)
    if last_seen is None:
        return {
            "status": "missing",
            "last_seen": None,
            "age_seconds": None,
        }

    current = float(now if now is not None else time.time())
    age_seconds = max(0.0, current - float(last_seen))
    status = "ok" if age_seconds <= stale_after_seconds else "stale"
    return {
        "status": status,
        "last_seen": float(last_seen),
        "age_seconds": round(age_seconds, 2),
    }


def build_overall_health_payload(
    db_status: str,
    cache_status: str,
    worker_health: Dict[str, Any],
) -> Dict[str, Any]:
    """Combine DB, cache, and worker health; degrade overall status if workers are not ok."""
    worker_status = worker_health.get("status", "missing")
    if db_status == "ok" and cache_status == "ok" and worker_status == "ok":
        overall = "ok"
    else:
        overall = "degraded"
    return {
        "status": overall,
        "checks": {
            "database": {"status": db_status},
            "cache": {"status": cache_status},
            "worker": worker_health,
        },
    }
