"""
Zero-downtime PostgreSQL monthly range-partitioning management for high-volume
audit and analytics tables:
  * ``audit_auditevent`` (partitioned by ``created_at``)
  * ``learning_analytics_interaction`` (partitioned by ``created_at``)

Provides:
  1. Idempotent monthly child partition creation (``CREATE TABLE IF NOT EXISTS ... PARTITION OF``),
     acquiring only ``SHARE UPDATE EXCLUSIVE`` on the parent table (non-blocking for reads/writes).
  2. Non-blocking expired partition detachment (``ALTER TABLE ... DETACH PARTITION ... CONCURRENTLY``
     on PostgreSQL 14+, preserving detached tables as standalone archive tables).
  3. Health check verification (``verify_partition_health``) used by ``apps.health``.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime
from datetime import timezone as dt_timezone
from typing import Any, Optional

from django.conf import settings
from django.db import connections
from django.utils import timezone

logger = logging.getLogger(__name__)

_PARTITION_SUFFIX_RE = re.compile(r"^.+_y(\d{4})m(\d{2})$")
_SAFE_IDENT_RE = re.compile(r"^[a-z_][a-z0-9_]*$")


@dataclass(frozen=True)
class PartitionedTableSpec:
    table_name: str
    partition_column: str = "created_at"
    retention_setting: str = "PARTITION_RETENTION_MONTHS"
    default_retention_months: int = 12
    precreate_months_ahead: int = 2

    def get_retention_months(self) -> int:
        val = getattr(settings, self.retention_setting, None)
        if val is None:
            val = getattr(
                settings, "PARTITION_RETENTION_MONTHS", self.default_retention_months
            )
        return max(1, int(val))


PARTITIONED_TABLES: tuple[PartitionedTableSpec, ...] = (
    PartitionedTableSpec(
        table_name="audit_auditevent",
        partition_column="created_at",
        retention_setting="AUDIT_PARTITION_RETENTION_MONTHS",
        default_retention_months=12,
        precreate_months_ahead=2,
    ),
    PartitionedTableSpec(
        table_name="learning_analytics_interaction",
        partition_column="created_at",
        retention_setting="ANALYTICS_PARTITION_RETENTION_MONTHS",
        default_retention_months=6,
        precreate_months_ahead=2,
    ),
)


def _validate_ident(ident: str) -> str:
    if not _SAFE_IDENT_RE.match(ident):
        raise ValueError(f"Unsafe SQL identifier: {ident!r}")
    return ident


def add_months(year: int, month: int, delta: int) -> tuple[int, int]:
    """Return ``(year, month)`` shifted by ``delta`` calendar months."""
    total = (year * 12 + (month - 1)) + delta
    new_year, zero_month = divmod(total, 12)
    return new_year, zero_month + 1


def month_bounds(year: int, month: int) -> tuple[datetime, datetime]:
    """Return UTC ``[start, end)`` bounds for the given calendar month."""
    start = datetime(year, month, 1, 0, 0, 0, tzinfo=dt_timezone.utc)
    next_year, next_month = add_months(year, month, 1)
    end = datetime(next_year, next_month, 1, 0, 0, 0, tzinfo=dt_timezone.utc)
    return start, end


def partition_name(table_name: str, year: int, month: int) -> str:
    _validate_ident(table_name)
    return f"{table_name}_y{year:04d}m{month:02d}"


def default_partition_name(table_name: str) -> str:
    _validate_ident(table_name)
    return f"{table_name}_default"


def parse_partition_suffix(name: str) -> Optional[tuple[int, int]]:
    match = _PARTITION_SUFFIX_RE.match(name)
    if not match:
        return None
    year, month = int(match.group(1)), int(match.group(2))
    if not 1 <= month <= 12:
        return None
    return year, month


def is_table_partitioned(cursor, table_name: str) -> bool:
    """Return True if ``table_name`` is a PostgreSQL declarative partitioned table (relkind='p')."""
    _validate_ident(table_name)
    cursor.execute(
        """
        SELECT c.relkind
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = current_schema()
          AND c.relname = %s
        """,
        [table_name],
    )
    row = cursor.fetchone()
    return bool(row and row[0] == "p")


def list_table_partitions(cursor, table_name: str) -> list[dict[str, Any]]:
    """List attached child partitions for ``table_name`` from PostgreSQL system catalogs."""
    _validate_ident(table_name)
    cursor.execute(
        """
        SELECT
            child.relname,
            pg_get_expr(child.relpartbound, child.oid) AS bound_expr,
            COALESCE(child.reltuples, 0)::bigint AS estimated_rows
        FROM pg_inherits inh
        JOIN pg_class parent ON parent.oid = inh.inhparent
        JOIN pg_namespace pns ON pns.oid = parent.relnamespace
        JOIN pg_class child ON child.oid = inh.inhrelid
        WHERE pns.nspname = current_schema()
          AND parent.relname = %s
        ORDER BY child.relname
        """,
        [table_name],
    )
    return [
        {
            "name": row[0],
            "bound": row[1],
            "estimated_rows": int(row[2] or 0),
        }
        for row in cursor.fetchall()
    ]


def ensure_default_partition_exists(cursor, table_name: str) -> str:
    """Create a safety DEFAULT partition if missing so out-of-range inserts never fail."""
    _validate_ident(table_name)
    default_name = default_partition_name(table_name)
    cursor.execute(
        f'CREATE TABLE IF NOT EXISTS "{default_name}" PARTITION OF "{table_name}" DEFAULT'
    )
    return default_name


def ensure_partition_exists(
    cursor, table_name: str, year: int, month: int
) -> tuple[str, bool]:
    """
    Create monthly range partition ``<table_name>_yYYYYmMM`` if it does not already exist.
    Acquires only ``SHARE UPDATE EXCLUSIVE`` on the parent table (zero-downtime for DML).
    """
    _validate_ident(table_name)
    part = partition_name(table_name, year, month)
    start, end = month_bounds(year, month)

    cursor.execute(
        "SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = current_schema() AND c.relname = %s",
        [part],
    )
    already_exists = cursor.fetchone() is not None

    if not already_exists:
        cursor.execute(
            f'CREATE TABLE IF NOT EXISTS "{part}" '
            f'PARTITION OF "{table_name}" '
            f"FOR VALUES FROM ('{start.isoformat()}') TO ('{end.isoformat()}')"
        )
    return part, not already_exists


def _pg_server_version(cursor) -> int:
    cursor.execute("SHOW server_version_num")
    row = cursor.fetchone()
    return int(row[0]) if row and row[0] else 0


def detach_expired_partitions(
    connection,
    table_name: str,
    retention_months: int,
    *,
    now: Optional[datetime] = None,
) -> list[str]:
    """
    Zero-downtime detach of monthly child partitions older than ``retention_months``.
    Uses ``DETACH PARTITION ... CONCURRENTLY`` on PostgreSQL 14+ (requires autocommit),
    preserving detached tables as standalone archive tables rather than dropping data.
    """
    _validate_ident(table_name)
    ref = (now or timezone.now()).astimezone(dt_timezone.utc)
    cutoff_year, cutoff_month = add_months(ref.year, ref.month, -retention_months)
    cutoff_ym = (cutoff_year, cutoff_month)

    detached: list[str] = []
    with connection.cursor() as cursor:
        pg_version = _pg_server_version(cursor)
        partitions = list_table_partitions(cursor, table_name)

    candidates = []
    for entry in partitions:
        part_name = entry["name"]
        ym = parse_partition_suffix(part_name)
        if ym is not None and ym < cutoff_ym:
            candidates.append(part_name)

    if not candidates:
        return detached

    use_concurrently = pg_version >= 140000
    prev_autocommit = connection.get_autocommit()

    for part_name in candidates:
        _validate_ident(part_name)
        try:
            if use_concurrently and not prev_autocommit:
                connection.set_autocommit(True)
            with connection.cursor() as cursor:
                if use_concurrently:
                    cursor.execute(
                        f'ALTER TABLE "{table_name}" DETACH PARTITION "{part_name}" CONCURRENTLY'
                    )
                else:
                    cursor.execute(
                        f'ALTER TABLE "{table_name}" DETACH PARTITION "{part_name}"'
                    )
            detached.append(part_name)
            logger.info(
                "Detached expired partition %s from %s (retention=%d months)",
                part_name,
                table_name,
                retention_months,
            )
        finally:
            if use_concurrently and not prev_autocommit:
                connection.set_autocommit(prev_autocommit)

    return detached


def rotate_partitions_for_all_tables(
    *,
    using: str = "default",
    retention_overrides: Optional[dict[str, int]] = None,
    months_ahead: Optional[int] = None,
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    """
    Create current + upcoming monthly partitions ahead of time and detach expired partitions
    for all registered high-volume tables.
    """
    conn = connections[using]
    if conn.vendor != "postgresql":
        return {
            "status": "skipped",
            "reason": "non_postgresql_backend",
            "engine": conn.vendor,
            "tables": {},
        }

    ref = (now or timezone.now()).astimezone(dt_timezone.utc)
    results: dict[str, Any] = {}

    for spec in PARTITIONED_TABLES:
        table_result: dict[str, Any] = {
            "created": [],
            "detached": [],
            "partitioned": False,
        }
        with conn.cursor() as cursor:
            if not is_table_partitioned(cursor, spec.table_name):
                table_result["status"] = "not_partitioned"
                results[spec.table_name] = table_result
                continue

            table_result["partitioned"] = True
            ensure_default_partition_exists(cursor, spec.table_name)

            ahead = (
                months_ahead
                if months_ahead is not None
                else spec.precreate_months_ahead
            )
            for delta in range(0, ahead + 1):
                y, m = add_months(ref.year, ref.month, delta)
                part, created = ensure_partition_exists(cursor, spec.table_name, y, m)
                if created:
                    table_result["created"].append(part)

        retention = (
            retention_overrides.get(spec.table_name)
            if retention_overrides and spec.table_name in retention_overrides
            else spec.get_retention_months()
        )
        table_result["detached"] = detach_expired_partitions(
            conn, spec.table_name, retention, now=ref
        )
        table_result["status"] = "ok"
        results[spec.table_name] = table_result

    return {
        "status": "ok",
        "engine": conn.vendor,
        "timestamp": ref.isoformat(),
        "tables": results,
    }


def verify_partition_health(
    *, using: str = "default", now: Optional[datetime] = None
) -> dict[str, Any]:
    """
    Verify partition readiness for ``audit_auditevent`` and ``learning_analytics_interaction``.

    Checks:
      * Declarative partitioning is active (``relkind = 'p'``)
      * Current month partition exists
      * Next month partition is pre-created ahead of time
      * Default safety partition exists
      * Reports any expired partitions pending detachment
    """
    conn = connections[using]
    if conn.vendor != "postgresql":
        return {
            "status": "healthy",
            "engine": conn.vendor,
            "note": "Declarative PostgreSQL partitioning check skipped on non-PostgreSQL backend.",
            "tables": {
                spec.table_name: {"status": "skipped", "engine": conn.vendor}
                for spec in PARTITIONED_TABLES
            },
        }

    ref = (now or timezone.now()).astimezone(dt_timezone.utc)
    cur_ym = (ref.year, ref.month)
    next_ym = add_months(ref.year, ref.month, 1)

    overall_status = "healthy"
    tables_report: dict[str, Any] = {}

    with conn.cursor() as cursor:
        for spec in PARTITIONED_TABLES:
            partitioned = is_table_partitioned(cursor, spec.table_name)
            if not partitioned:
                overall_status = "unhealthy"
                tables_report[spec.table_name] = {
                    "status": "unhealthy",
                    "partitioned": False,
                    "error": f"Table {spec.table_name} is not declaratively partitioned.",
                }
                continue

            partitions = list_table_partitions(cursor, spec.table_name)
            attached_names = {p["name"] for p in partitions}

            cur_part = partition_name(spec.table_name, *cur_ym)
            next_part = partition_name(spec.table_name, *next_ym)
            def_part = default_partition_name(spec.table_name)

            retention = spec.get_retention_months()
            cutoff_ym = add_months(ref.year, ref.month, -retention)
            expired_attached = [
                p["name"]
                for p in partitions
                if (ym := parse_partition_suffix(p["name"])) is not None
                and ym < cutoff_ym
            ]

            missing = []
            if cur_part not in attached_names:
                missing.append(cur_part)
            if next_part not in attached_names:
                missing.append(next_part)

            table_status = "healthy"
            if cur_part not in attached_names:
                table_status = "unhealthy"
                overall_status = "unhealthy"
            elif next_part not in attached_names or def_part not in attached_names:
                table_status = "degraded"
                if overall_status == "healthy":
                    overall_status = "degraded"
            elif expired_attached:
                table_status = "degraded"
                if overall_status == "healthy":
                    overall_status = "degraded"

            tables_report[spec.table_name] = {
                "status": table_status,
                "partitioned": True,
                "current_partition": cur_part,
                "current_partition_present": cur_part in attached_names,
                "next_partition": next_part,
                "next_partition_present": next_part in attached_names,
                "default_partition_present": def_part in attached_names,
                "attached_partition_count": len(partitions),
                "expired_partitions_pending_detach": expired_attached,
                "retention_months": retention,
            }

    return {
        "status": overall_status,
        "engine": conn.vendor,
        "checked_at": ref.isoformat(),
        "tables": tables_report,
    }
