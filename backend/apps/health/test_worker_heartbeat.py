from .worker_heartbeat import (
    DEFAULT_HEARTBEAT_KEY,
    DEFAULT_HEARTBEAT_TTL_SECONDS,
    build_overall_health_payload,
    check_worker_health,
    publish_worker_heartbeat,
)


def test_publish_writes_timestamp_with_short_ttl():
    store = {}
    recorded_ttls = {}

    def fake_set(key, value, ttl):
        store[key] = value
        recorded_ttls[key] = ttl

    ts = publish_worker_heartbeat(fake_set, now=1000.0)
    assert ts == 1000.0
    assert store[DEFAULT_HEARTBEAT_KEY] == 1000.0
    assert recorded_ttls[DEFAULT_HEARTBEAT_KEY] == DEFAULT_HEARTBEAT_TTL_SECONDS


def test_worker_health_ok_state():
    store = {DEFAULT_HEARTBEAT_KEY: 970.0}
    worker = check_worker_health(store.get, stale_after_seconds=90, now=1000.0)
    assert worker["status"] == "ok"
    assert worker["age_seconds"] == 30.0
    overall = build_overall_health_payload("ok", "ok", worker)
    assert overall["status"] == "ok"


def test_worker_health_stale_state_degrades_overall():
    store = {DEFAULT_HEARTBEAT_KEY: 800.0}
    worker = check_worker_health(store.get, stale_after_seconds=90, now=1000.0)
    assert worker["status"] == "stale"
    assert worker["age_seconds"] == 200.0
    overall = build_overall_health_payload("ok", "ok", worker)
    assert overall["status"] == "degraded"


def test_worker_health_missing_state_degrades_overall():
    store = {}
    worker = check_worker_health(store.get, stale_after_seconds=90, now=1000.0)
    assert worker["status"] == "missing"
    assert worker["last_seen"] is None
    assert worker["age_seconds"] is None
    overall = build_overall_health_payload("ok", "ok", worker)
    assert overall["status"] == "degraded"
