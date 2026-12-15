# Database Connection Pooling, PgBouncer & Orphan Socket Reaping

## 1. Overview

High-concurrency Django deployments can quickly exhaust PostgreSQL's `max_connections` (default `97`–`100`) if every ASGI/WSGI worker and Celery process holds idle persistent connections. Atelier uses a two-layer pooling and reaping architecture:

1. **PgBouncer Transaction Pooling** (`infra/docker-compose.yml`, `docker-compose.yml`, `infra/pgbouncer/pgbouncer.ini`):
   - Multiplexes up to `1000` Django/worker client connections onto `25` backend PostgreSQL connections (`reserve_pool_size = 5`).
   - Enforces TCP keepalives (`tcp_keepalive = 1`, `tcp_keepidle = 60`, `tcp_keepintvl = 10`, `tcp_keepcnt = 5`) and `idle_transaction_timeout = 300`.
2. **Django Persistent Connection & Keepalive Tuning** (`backend/config/settings.py`):
   - `USE_PGBOUNCER=true`: Sets `CONN_MAX_AGE=0`, `CONN_HEALTH_CHECKS=True`, and `DISABLE_SERVER_SIDE_CURSORS=True` so Django returns transaction-pooled connections cleanly after each request.
   - `USE_PGBOUNCER=false` (direct PostgreSQL): Defaults `CONN_MAX_AGE=60` with `CONN_HEALTH_CHECKS=True` and libpq TCP keepalives (`connect_timeout=10`, `keepalives=1`, `keepalives_idle=60`, `keepalives_interval=10`, `keepalives_count=5`).

## 2. Orphan & Stale Connection Reaping

- **`DatabaseConnectionReaperMiddleware`** (`apps.core.middleware.db_pool_monitor`): Periodically (every `DB_REAPER_PROBE_INTERVAL_SECONDS`, default `30s`) calls `close_old_connections()` and probes `conn.is_usable()` across all configured DB aliases, immediately closing zombie sockets.
- **Celery Periodic Probe** (`core.reap_orphan_db_connections`): Runs every `60s` via `CELERY_BEAT_SCHEDULE` to probe DB connections, inspect `pg_stat_activity` for `idle in transaction` sessions exceeding `DB_IDLE_IN_TRANSACTION_TIMEOUT_SECONDS` (default `300s`), and optionally terminate orphaned backends when `DB_REAPER_TERMINATE_ORPHANS=true`.

## 3. Prometheus Metrics (`django_prometheus`)

Metrics are exported on `/metrics` via `django_prometheus` and `prometheus_client`:

| Metric | Type | Description |
| :--- | :--- | :--- |
| `django_db_new_connections_total` | Counter | Connections opened per alias/vendor (`django_prometheus`) |
| `django_db_execute_total` | Counter | Query executions per alias/vendor (`django_prometheus`) |
| `django_db_errors_total` | Counter | Database errors by exception type (`django_prometheus`) |
| `db_pool_active` | Gauge | Active queries from `pg_stat_activity` |
| `db_pool_idle` | Gauge | Idle PostgreSQL sessions |
| `db_pool_total` | Gauge | Total PostgreSQL connections |
| `db_pool_waiting` | Gauge | Connections waiting on lock/IO events |
| `db_pool_idle_in_transaction` | Gauge | Sessions stuck in `idle in transaction` past threshold |
| `db_conn_max_age_seconds` | Gauge | Effective `CONN_MAX_AGE` setting |
| `db_unusable_connections_closed_total` | Counter | Zombie Django connection handles closed by reaper |
| `db_orphan_connections_reaped_total` | Counter | Orphaned PostgreSQL backends terminated by reaper |
