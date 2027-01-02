import time
from typing import Dict, Optional

DEFAULT_TTL_SECONDS = 300


def issue_signed_upload_url(
    object_key: str,
    ttl_seconds: int = DEFAULT_TTL_SECONDS,
    now: Optional[float] = None,
    base_url: str = "https://storage.example.com/uploads",
) -> Dict[str, object]:
    ts = int(now if now is not None else time.time())
    expires_at = ts + ttl_seconds
    signature = f"sig-{abs(hash((object_key, expires_at))) % 1_000_000:06d}"
    return {
        "upload_url": f"{base_url}/{object_key}?expires={expires_at}&sig={signature}",
        "object_key": object_key,
        "expires_at": expires_at,
        "ttl_seconds": ttl_seconds,
    }


def is_signed_url_expired(
    expires_at: int, now: Optional[float] = None, skew_seconds: int = 5
) -> bool:
    ts = int(now if now is not None else time.time())
    return ts + skew_seconds >= expires_at
