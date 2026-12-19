from .rate_limit import OrgQuotaStore, build_quota_response_payload


def test_tracks_counts_and_sets_quota_headers():
    store = OrgQuotaStore(tier_limits={"free": 2, "pro": 5}, window_seconds=60)
    d1 = store.check_and_increment("org-1", tier="free", now=1000)
    assert d1.allowed is True
    assert d1.limit == 2
    assert d1.remaining == 1
    headers = d1.to_headers()
    assert headers["X-RateLimit-Limit"] == "2"
    assert headers["X-RateLimit-Remaining"] == "1"
    assert "X-RateLimit-Reset" in headers


def test_rejects_overage_with_429_and_retry_after():
    store = OrgQuotaStore(tier_limits={"free": 2}, window_seconds=60)
    assert store.check_and_increment("org-1", tier="free", now=1000).allowed is True
    assert store.check_and_increment("org-1", tier="free", now=1010).allowed is True
    over = store.check_and_increment("org-1", tier="free", now=1020)
    status, body, headers = build_quota_response_payload(over)
    assert over.allowed is False
    assert status == 429
    assert body["retry_after"] == over.retry_after
    assert int(headers["Retry-After"]) >= 1
    assert headers["X-RateLimit-Remaining"] == "0"


def test_respects_different_plan_tiers():
    store = OrgQuotaStore(tier_limits={"free": 1, "pro": 3}, window_seconds=60)
    assert store.check_and_increment("org-free", tier="free", now=1000).allowed is True
    assert store.check_and_increment("org-free", tier="free", now=1001).allowed is False
    assert store.check_and_increment("org-pro", tier="pro", now=1000).allowed is True
    assert store.check_and_increment("org-pro", tier="pro", now=1001).allowed is True
    assert store.check_and_increment("org-pro", tier="pro", now=1002).allowed is True
    assert store.check_and_increment("org-pro", tier="pro", now=1003).allowed is False


def test_resets_count_on_billing_window_rollover():
    store = OrgQuotaStore(tier_limits={"free": 1}, window_seconds=60)
    assert store.check_and_increment("org-1", tier="free", now=1000).allowed is True
    assert store.check_and_increment("org-1", tier="free", now=1010).allowed is False
    # Next 60s window starts at 1020 -> counter resets
    rolled = store.check_and_increment("org-1", tier="free", now=1020)
    assert rolled.allowed is True
    assert rolled.remaining == 0
