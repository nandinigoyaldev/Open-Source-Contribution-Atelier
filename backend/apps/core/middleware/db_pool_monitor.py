import logging
import threading
import time
from typing import Any, Dict, Tuple

from django.conf import settings
from django.core.cache import cache
from django.db import close_old_connections, connection, connections

logger = logging.getLogger(__name__)

# Prometheus metrics setup (optional dependency / safe duplicate registration handling)
try:
    from prometheus_client import Counter, Gauge

    DB_POOL_ACTIVE = Gauge("db_pool_active", "Active database connections")
    DB_POOL_IDLE = Gauge("db_pool_idle", "Idle database connections")
    DB_POOL_TOTAL = Gauge("db_pool_total", "Total database connections")
    DB_POOL_WAITING = Gauge("db_pool_waiting", "Database connections waiting on events")
    DB_POOL_IDLE_IN_TX = Gauge(
        "db_pool_idle_in_transaction",
        "PostgreSQL sessions stuck in idle in transaction",
    )
    DB_CONN_MAX_AGE_GAUGE = Gauge(
        "db_conn_max_age_seconds", "Configured effective CONN_MAX_AGE in seconds"
    )
    DB_UNUSABLE_CONNECTIONS_CLOSED = Counter(
        "db_unusable_connections_closed_total",
        "Total unusable/zombie Django DB connections closed by the reaper",
        ["alias"],
    )
    DB_ORPHAN_CONNECTIONS_REAPED = Counter(
        "db_orphan_connections_reaped_total",
        "Total orphaned PostgreSQL idle-in-transaction backends terminated",
    )
except Exception:
    DB_POOL_ACTIVE = None
    DB_POOL_IDLE = None
    DB_POOL_TOTAL = None
    DB_POOL_WAITING = None
    DB_POOL_IDLE_IN_TX = None
    DB_CONN_MAX_AGE_GAUGE = None
    DB_UNUSABLE_CONNECTIONS_CLOSED = None
    DB_ORPHAN_CONNECTIONS_REAPED = None


CACHE_KEY_HISTORY = "db_pool_metrics_history"
CACHE_KEY_LATEST = "db_pool_latest_metrics"
CACHE_KEY_CONN_MAX_AGE = "DYNAMIC_CONN_MAX_AGE"
HISTORY_RETENTION_SECONDS = 900  # 15 minutes


def get_conn_max_age() -> int:
    """Retrieve the effective CONN_MAX_AGE from cache or settings."""
    val = cache.get(CACHE_KEY_CONN_MAX_AGE)
    if val is not None:
        try:
            return int(val)
        except (ValueError, TypeError):
            pass
    return getattr(settings, "CONN_MAX_AGE", 15)


def set_conn_max_age(new_age: int) -> int:
    """Set the effective CONN_MAX_AGE in cache, bounded between 0 and 600 seconds."""
    bounded_age = max(0, min(600, int(new_age)))
    cache.set(CACHE_KEY_CONN_MAX_AGE, bounded_age, timeout=None)
    return bounded_age


def fetch_postgres_pool_stats() -> Tuple[int, int, int, int]:
    """
    Query PostgreSQL pg_stat_activity for connection pool utilization.
    Returns tuple: (active, idle, total, waiting_count)
    """
    if connection.vendor != "postgresql":
        # Fallback for non-PostgreSQL (SQLite, tests, etc.)
        mock_stats = cache.get("db_pool_mock_stats")
        if mock_stats and isinstance(mock_stats, dict):
            return (
                int(mock_stats.get("active", 1)),
                int(mock_stats.get("idle", 0)),
                int(mock_stats.get("total", 1)),
                int(mock_stats.get("waiting", 0)),
            )
        return (1, 0, 1, 0)

    try:
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT
                    COALESCE(COUNT(CASE WHEN state = 'active' THEN 1 END), 0) AS active,
                    COALESCE(COUNT(CASE WHEN state = 'idle' THEN 1 END), 0) AS idle,
                    COALESCE(COUNT(*), 0) AS total,
                    COALESCE(COUNT(CASE WHEN wait_event IS NOT NULL THEN 1 END), 0) AS waiting
                FROM pg_stat_activity
                """)
            row = cursor.fetchone()
            if row:
                return (int(row[0]), int(row[1]), int(row[2]), int(row[3]))
    except Exception as e:
        logger.debug("Failed to query pg_stat_activity: %s", e)

    return (1, 0, 1, 0)


def record_pool_metrics(
    active: int,
    idle: int,
    total: int,
    wait_time_ms: float,
    *,
    waiting: int = 0,
    idle_in_tx: int = 0,
) -> Dict[str, Any]:
    """Record metric snapshot to Prometheus gauges and Django cache history."""
    now = time.time()
    entry = {
        "timestamp": now,
        "active": active,
        "idle": idle,
        "total": total,
        "waiting": waiting,
        "idle_in_transaction": idle_in_tx,
        "wait_time_ms": wait_time_ms,
    }

    # Update Prometheus gauges if available
    if DB_POOL_ACTIVE is not None:
        try:
            DB_POOL_ACTIVE.set(active)
            DB_POOL_IDLE.set(idle)
            DB_POOL_TOTAL.set(total)
            if DB_POOL_WAITING is not None:
                DB_POOL_WAITING.set(waiting)
            if DB_POOL_IDLE_IN_TX is not None:
                DB_POOL_IDLE_IN_TX.set(idle_in_tx)
            if DB_CONN_MAX_AGE_GAUGE is not None:
                DB_CONN_MAX_AGE_GAUGE.set(get_conn_max_age())
        except Exception:
            pass

    # Save latest entry
    cache.set(CACHE_KEY_LATEST, entry, timeout=3600)

    # Append to history list in cache
    history = cache.get(CACHE_KEY_HISTORY) or []
    cutoff = now - HISTORY_RETENTION_SECONDS
    history = [e for e in history if e.get("timestamp", 0) >= cutoff]
    history.append(entry)
    cache.set(CACHE_KEY_HISTORY, history, timeout=1800)

    return entry


class DatabasePoolMonitorMiddleware:
    """
    Middleware that records DB connection pool stats per request,
    updates Prometheus gauges, and dynamically syncs CONN_MAX_AGE.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Update CONN_MAX_AGE dynamically on active DB connections
        effective_age = get_conn_max_age()
        for conn in connections.all():
            conn.settings_dict["CONN_MAX_AGE"] = effective_age

        start_time = time.perf_counter()

        # Gather pool stats at start
        active_start, idle_start, total_start, waiting_start = (
            fetch_postgres_pool_stats()
        )

        response = self.get_response(request)

        elapsed_ms = (time.perf_counter() - start_time) * 1000

        # Wait time if connection was blocked (waiting > 0 or test simulated wait time)
        wait_time_ms = elapsed_ms if waiting_start > 0 else 0.0
        simulated_wait = getattr(request, "_simulated_wait_time_ms", None)
        if simulated_wait is not None:
            wait_time_ms = float(simulated_wait)

        # Record end-of-request stats snapshot
        active_end, idle_end, total_end, waiting_end = fetch_postgres_pool_stats()
        record_pool_metrics(
            active_end, idle_end, total_end, wait_time_ms, waiting=waiting_end
        )

        return response


def probe_and_reap_connections(
    *,
    idle_in_tx_seconds: int | None = None,
    terminate_orphans: bool | None = None,
) -> Dict[str, Any]:
    """
    Close expired Django connections, probe active connection handles for usability
    (reaping broken/orphan sockets), and optionally terminate stale PostgreSQL
    ``idle in transaction`` backends.
    """
    close_old_connections()
    closed_aliases: list[str] = []

    for conn in connections.all():
        if conn.connection is None:
            continue
        try:
            if not conn.is_usable():
                conn.close()
                closed_aliases.append(conn.alias)
                if DB_UNUSABLE_CONNECTIONS_CLOSED is not None:
                    DB_UNUSABLE_CONNECTIONS_CLOSED.labels(alias=conn.alias).inc()
        except Exception as exc:
            logger.warning("Closing unusable DB connection '%s': %s", conn.alias, exc)
            try:
                conn.close()
            except Exception:
                pass
            closed_aliases.append(conn.alias)
            if DB_UNUSABLE_CONNECTIONS_CLOSED is not None:
                DB_UNUSABLE_CONNECTIONS_CLOSED.labels(alias=conn.alias).inc()

    idle_timeout = (
        idle_in_tx_seconds
        if idle_in_tx_seconds is not None
        else int(getattr(settings, "DB_IDLE_IN_TRANSACTION_TIMEOUT_SECONDS", 300))
    )
    should_terminate = (
        terminate_orphans
        if terminate_orphans is not None
        else bool(getattr(settings, "DB_REAPER_TERMINATE_ORPHANS", False))
    )

    orphan_pids: list[int] = []
    terminated_pids: list[int] = []

    if connection.vendor == "postgresql":
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT pid
                    FROM pg_stat_activity
                    WHERE datname = current_database()
                      AND pid <> pg_backend_pid()
                      AND backend_type = 'client backend'
                      AND state IN ('idle in transaction', 'idle in transaction (aborted)')
                      AND state_change < NOW() - (%s * INTERVAL '1 second')
                    """,
                    [idle_timeout],
                )
                orphan_pids = [int(row[0]) for row in cursor.fetchall()]

                if should_terminate and orphan_pids:
                    for pid in orphan_pids:
                        cursor.execute("SELECT pg_terminate_backend(%s)", [pid])
                        res = cursor.fetchone()
                        if res and res[0]:
                            terminated_pids.append(pid)
                    if terminated_pids and DB_ORPHAN_CONNECTIONS_REAPED is not None:
                        DB_ORPHAN_CONNECTIONS_REAPED.inc(len(terminated_pids))
        except Exception as exc:
            logger.debug("PostgreSQL orphan connection probe skipped: %s", exc)

    active, idle, total, waiting = fetch_postgres_pool_stats()
    record_pool_metrics(
        active,
        idle,
        total,
        0.0,
        waiting=waiting,
        idle_in_tx=len(orphan_pids),
    )

    return {
        "closed_unusable_aliases": closed_aliases,
        "orphan_idle_in_tx_pids": orphan_pids,
        "terminated_pids": terminated_pids,
        "pool": {
            "active": active,
            "idle": idle,
            "total": total,
            "waiting": waiting,
        },
    }


class DatabaseConnectionReaperMiddleware:
    """
    Lightweight connection reaper middleware that periodically probes Django DB
    connections for stale/zombie sockets and updates Prometheus pool gauges.
    """

    _lock = threading.Lock()
    _last_probe_monotonic: float = 0.0

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        interval = max(
            1, int(getattr(settings, "DB_REAPER_PROBE_INTERVAL_SECONDS", 30))
        )
        now = time.monotonic()
        should_probe = False
        if now - DatabaseConnectionReaperMiddleware._last_probe_monotonic >= interval:
            with DatabaseConnectionReaperMiddleware._lock:
                if (
                    now - DatabaseConnectionReaperMiddleware._last_probe_monotonic
                    >= interval
                ):
                    DatabaseConnectionReaperMiddleware._last_probe_monotonic = now
                    should_probe = True

        if should_probe:
            try:
                probe_and_reap_connections()
            except Exception as exc:
                logger.debug("DatabaseConnectionReaperMiddleware probe failed: %s", exc)

        return self.get_response(request)
