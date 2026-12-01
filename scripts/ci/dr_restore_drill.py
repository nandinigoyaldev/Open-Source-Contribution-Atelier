#!/usr/bin/env python3
"""Automated, isolated database backup and restore drill."""

from __future__ import annotations

import argparse
import base64
import binascii
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Iterable, Mapping, Optional

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


class DrillError(RuntimeError):
    """A safe, user-facing disaster recovery validation failure."""


class ValidationReport:
    def __init__(self) -> None:
        self.checks: list[tuple[str, bool, str]] = []

    def add(self, name: str, passed: bool, detail: str = "") -> None:
        self.checks.append((name, passed, detail))

    def failed(self) -> bool:
        return any(not passed for _, passed, _ in self.checks)

    def print(self) -> None:
        for name, passed, detail in self.checks:
            status = "PASS" if passed else "FAIL"
            suffix = f" - {detail}" if detail else ""
            print(f"{status}: {name}{suffix}")


def _run(
    command: list[str],
    *,
    env: Optional[Mapping[str, str]] = None,
    timeout: int = 120,
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command,
            env=dict(env) if env is not None else os.environ.copy(),
            check=True,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise DrillError(f"Required executable not found: {command[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise DrillError(f"Command timed out: {command[0]}") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip()
        if detail:
            detail = " " + detail.splitlines()[-1][:500]
        raise DrillError(f"Command failed: {command[0]}{detail}") from exc


def validate_secret_key(secret_key: object) -> tuple[bool, str]:
    if not isinstance(secret_key, str) or not secret_key:
        return False, "SECRET_KEY is missing"
    if len(secret_key) < 50:
        return False, "SECRET_KEY is shorter than 50 characters"
    return True, "SECRET_KEY is available and meets the minimum length"


def validate_field_encryption_key(raw: object) -> tuple[bool, str]:
    if isinstance(raw, list):
        values = [str(value).strip() for value in raw if str(value).strip()]
    elif isinstance(raw, str):
        values = [value.strip() for value in raw.split(",") if value.strip()]
    else:
        values = []
    if not values:
        return False, "FIELD_ENCRYPTION_KEY is missing"

    for value in values:
        try:
            decoded = base64.b64decode(value, validate=True)
        except (binascii.Error, ValueError):
            try:
                decoded = base64.urlsafe_b64decode(value)
            except (binascii.Error, ValueError):
                return False, "FIELD_ENCRYPTION_KEY contains invalid base64"
        if len(decoded) != 32:
            return False, "FIELD_ENCRYPTION_KEY decodes to other than 32 bytes"
    return True, f"FIELD_ENCRYPTION_KEY valid ({len(values)} key(s))"


def validate_encryption_configuration(report: ValidationReport) -> None:
    from django.conf import settings

    passed, detail = validate_secret_key(getattr(settings, "SECRET_KEY", None))
    report.add("Encryption: SECRET_KEY", passed, detail)

    raw = getattr(settings, "FIELD_ENCRYPTION_KEY_RAW", None)
    if raw is None:
        raw = getattr(settings, "FIELD_ENCRYPTION_KEY", None)
    passed, detail = validate_field_encryption_key(raw)
    report.add("Encryption: field key", passed, detail)

    keys_raw = getattr(settings, "TENANT_ENCRYPTION_KEYS", "")
    primary_raw = getattr(settings, "TENANT_ENCRYPTION_PRIMARY_KEY", "")
    if not str(keys_raw).strip() and not str(primary_raw).strip():
        report.add(
            "Encryption: tenant keys",
            True,
            "optional tenant encryption is not configured",
        )
        return
    try:
        from apps.core.tenant_crypto import load_master_keys

        master_keys = load_master_keys()
        report.add(
            "Encryption: tenant keys",
            True,
            f"{len(master_keys.keys)} valid key(s); primary key is configured",
        )
    except Exception as exc:
        report.add(
            "Encryption: tenant keys",
            False,
            f"invalid tenant encryption configuration: {exc.__class__.__name__}",
        )


def backup_sqlite_database(source_path: Path, backup_path: Path) -> None:
    if not source_path.is_file():
        raise DrillError("Configured SQLite source database does not exist")
    if source_path.resolve() == backup_path.resolve():
        raise DrillError("SQLite backup path must differ from the source database")
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    source = sqlite3.connect(f"file:{source_path}?mode=ro", uri=True)
    try:
        destination = sqlite3.connect(str(backup_path))
        try:
            source.backup(destination)
            destination.commit()
        finally:
            destination.close()
    finally:
        source.close()


def restore_sqlite_backup(backup_path: Path, restored_path: Path) -> None:
    if not backup_path.is_file():
        raise DrillError("SQLite backup file does not exist")
    restored_path.parent.mkdir(parents=True, exist_ok=True)
    source = sqlite3.connect(f"file:{backup_path}?mode=ro", uri=True)
    try:
        destination = sqlite3.connect(str(restored_path))
        try:
            source.backup(destination)
            destination.commit()
        finally:
            destination.close()
    finally:
        source.close()


def sqlite_tables(connection: sqlite3.Connection) -> set[str]:
    rows = connection.execute(
        "SELECT name FROM sqlite_schema "
        "WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    )
    return {str(row[0]) for row in rows}


def sqlite_indexes(connection: sqlite3.Connection) -> set[str]:
    rows = connection.execute(
        "SELECT name FROM sqlite_schema "
        "WHERE type='index' AND name NOT LIKE 'sqlite_%'"
    )
    return {str(row[0]) for row in rows}


def sqlite_row_counts(
    connection: sqlite3.Connection, tables: Iterable[str]
) -> dict[str, int]:
    counts: dict[str, int] = {}
    for table in sorted(tables):
        escaped = table.replace('"', '""')
        counts[table] = int(
            connection.execute(f'SELECT COUNT(*) FROM "{escaped}"').fetchone()[0]
        )
    return counts


def validate_sqlite_database(
    source_path: Path, backup_path: Path, restored_path: Path
) -> ValidationReport:
    report = ValidationReport()

    backup_sqlite_database(source_path, backup_path)
    report.add("SQLite backup", backup_path.is_file(), "consistent backup created")

    restore_sqlite_backup(backup_path, restored_path)
    report.add(
        "SQLite restore", restored_path.is_file(), "backup restored to temporary file"
    )

    source = sqlite3.connect(f"file:{source_path}?mode=ro", uri=True)
    restored = sqlite3.connect(f"file:{restored_path}?mode=ro", uri=True)
    try:
        integrity = restored.execute("PRAGMA integrity_check").fetchone()[0]
        report.add("SQLite integrity", integrity == "ok", str(integrity))

        foreign_key_errors = restored.execute("PRAGMA foreign_key_check").fetchall()
        report.add(
            "SQLite foreign keys",
            not foreign_key_errors,
            "no violations" if not foreign_key_errors else "violations detected",
        )

        source_tables = sqlite_tables(source)
        restored_tables = sqlite_tables(restored)
        missing = sorted(source_tables - restored_tables)
        extra = sorted(restored_tables - source_tables)
        report.add(
            "SQLite tables",
            not missing and not extra,
            (
                "table lists match"
                if not missing and not extra
                else f"missing={missing}, extra={extra}"
            ),
        )

        source_indexes = sqlite_indexes(source)
        restored_indexes = sqlite_indexes(restored)
        missing_indexes = sorted(source_indexes - restored_indexes)
        extra_indexes = sorted(restored_indexes - source_indexes)
        report.add(
            "SQLite indexes",
            not missing_indexes and not extra_indexes,
            (
                "index lists match"
                if not missing_indexes and not extra_indexes
                else f"missing={missing_indexes}, extra={extra_indexes}"
            ),
        )

        source_counts = sqlite_row_counts(source, source_tables)
        restored_counts = sqlite_row_counts(restored, restored_tables)
        mismatches = {
            table: (source_counts.get(table), restored_counts.get(table))
            for table in sorted(set(source_counts) | set(restored_counts))
            if source_counts.get(table) != restored_counts.get(table)
        }
        report.add(
            "SQLite row counts",
            not mismatches,
            "row counts match" if not mismatches else f"mismatches={mismatches}",
        )
    finally:
        source.close()
        restored.close()
    return report


def _postgres_engine(engine: str) -> bool:
    return "postgresql" in engine or "postgis" in engine


def _postgres_dump(source: Mapping[str, object], dump_path: Path) -> None:
    env = os.environ.copy()
    if source.get("PASSWORD"):
        env["PGPASSWORD"] = str(source["PASSWORD"])
    command = [
        "pg_dump",
        "-h",
        str(source.get("HOST") or "127.0.0.1"),
        "-p",
        str(source.get("PORT") or 5432),
        "-U",
        str(source.get("USER") or ""),
        "-d",
        str(source.get("NAME") or ""),
        "-F",
        "c",
        "-f",
        str(dump_path),
        "--no-password",
    ]
    _run(command, env=env)


def _free_tcp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def start_postgres_container(container_name: str) -> tuple[str, int]:
    if shutil.which("docker") is None:
        raise DrillError("Docker executable is not available")
    _run(["docker", "info"], timeout=30)
    port = _free_tcp_port()
    password = "drill_restore_only"
    command = [
        "docker",
        "run",
        "-d",
        "--name",
        container_name,
        "-e",
        f"POSTGRES_PASSWORD={password}",
        "-e",
        "POSTGRES_USER=drill_restore",
        "-e",
        "POSTGRES_DB=drill_restore",
        "-p",
        f"127.0.0.1:{port}:5432",
        "postgres:15-alpine",
    ]
    _run(command)

    deadline = time.monotonic() + 60
    env = os.environ.copy()
    env["PGPASSWORD"] = password
    while time.monotonic() < deadline:
        try:
            _run(
                [
                    "pg_isready",
                    "-h",
                    "127.0.0.1",
                    "-p",
                    str(port),
                    "-U",
                    "drill_restore",
                    "-d",
                    "drill_restore",
                ],
                env=env,
                timeout=5,
            )
            return "drill_restore", port
        except DrillError:
            time.sleep(1)
    raise DrillError("Temporary PostgreSQL container did not become healthy")


def cleanup_postgres_container(container_name: str) -> str:
    try:
        result = subprocess.run(
            ["docker", "rm", "-f", container_name],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip()
            return detail[:500] or "docker rm failed"
        return ""
    except (OSError, subprocess.TimeoutExpired) as exc:
        return exc.__class__.__name__


def _postgres_connection(
    host: str,
    port: int,
    user: str,
    password: str,
    database: str,
):
    import psycopg

    return psycopg.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        dbname=database,
        connect_timeout=10,
    )


def postgres_tables(connection) -> set[str]:
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT tablename
            FROM pg_tables
            WHERE schemaname NOT IN ('pg_catalog', 'information_schema')
            """)
        return {str(row[0]) for row in cursor.fetchall()}


def postgres_indexes(connection) -> set[str]:
    with connection.cursor() as cursor:
        cursor.execute("""
            SELECT indexname
            FROM pg_indexes
            WHERE schemaname NOT IN ('pg_catalog', 'information_schema')
            """)
        return {str(row[0]) for row in cursor.fetchall()}


def postgres_row_counts(connection, tables: Iterable[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    with connection.cursor() as cursor:
        for table in sorted(tables):
            cursor.execute(
                'SELECT COUNT(*) FROM "public"."{}"'.format(table.replace('"', '""'))
            )
            counts[table] = int(cursor.fetchone()[0])
    return counts


def validate_postgres_database(
    source: Mapping[str, object],
    dump_path: Path,
) -> tuple[ValidationReport, Optional[dict[str, object]]]:
    report = ValidationReport()
    container_name = f"dr-restore-{uuid.uuid4().hex[:12]}"
    database = ""
    port = 0
    restored_config: Optional[dict[str, object]] = None
    try:
        _postgres_dump(source, dump_path)
        report.add(
            "PostgreSQL dump", dump_path.is_file(), "custom-format pg_dump completed"
        )

        database, port = start_postgres_container(container_name)
        report.add(
            "PostgreSQL restore container",
            True,
            "temporary PostgreSQL 15 container healthy",
        )
        restored_config = {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": database,
            "USER": "drill_restore",
            "PASSWORD": "drill_restore_only",
            "HOST": "127.0.0.1",
            "PORT": port,
        }

        password = "drill_restore_only"
        env = os.environ.copy()
        env["PGPASSWORD"] = password
        restore_command = [
            "pg_restore",
            "-h",
            "127.0.0.1",
            "-p",
            str(port),
            "-U",
            "drill_restore",
            "-d",
            database,
            "--clean",
            "--if-exists",
            "--exit-on-error",
            "--single-transaction",
            "--no-password",
            str(dump_path),
        ]
        _run(restore_command, env=env)
        report.add(
            "PostgreSQL restore", True, "pg_restore completed with fail-fast options"
        )

        source_connection = _postgres_connection(
            str(source.get("HOST") or "127.0.0.1"),
            int(source.get("PORT") or 5432),
            str(source.get("USER") or ""),
            str(source.get("PASSWORD") or ""),
            str(source.get("NAME") or ""),
        )
        restored_connection = _postgres_connection(
            "127.0.0.1", port, "drill_restore", password, database
        )
        try:
            source_tables = postgres_tables(source_connection)
            restored_tables = postgres_tables(restored_connection)
            missing = sorted(source_tables - restored_tables)
            extra = sorted(restored_tables - source_tables)
            report.add(
                "PostgreSQL tables",
                not missing and not extra,
                (
                    "table lists match"
                    if not missing and not extra
                    else f"missing={missing}, extra={extra}"
                ),
            )

            source_indexes = postgres_indexes(source_connection)
            restored_indexes = postgres_indexes(restored_connection)
            missing_indexes = sorted(source_indexes - restored_indexes)
            extra_indexes = sorted(restored_indexes - source_indexes)
            report.add(
                "PostgreSQL indexes",
                not missing_indexes and not extra_indexes,
                (
                    "index lists match"
                    if not missing_indexes and not extra_indexes
                    else f"missing={missing_indexes}, extra={extra_indexes}"
                ),
            )

            source_counts = postgres_row_counts(source_connection, source_tables)
            restored_counts = postgres_row_counts(restored_connection, restored_tables)
            mismatches = {
                table: (source_counts.get(table), restored_counts.get(table))
                for table in sorted(set(source_counts) | set(restored_counts))
                if source_counts.get(table) != restored_counts.get(table)
            }
            report.add(
                "PostgreSQL row counts",
                not mismatches,
                "row counts match" if not mismatches else f"mismatches={mismatches}",
            )
            passed, detail = run_migration_check(restored_config=restored_config)
            report.add("PostgreSQL isolated migration check", passed, detail)
        finally:
            source_connection.close()
            restored_connection.close()
    except DrillError as exc:
        report.add("PostgreSQL drill", False, str(exc))
    finally:
        cleanup_detail = cleanup_postgres_container(container_name)
        report.add(
            "PostgreSQL temporary container cleanup",
            not cleanup_detail,
            "container removed" if not cleanup_detail else cleanup_detail,
        )
    return report, restored_config


def run_migration_check(
    database_alias: str = "default",
    restored_config: Optional[dict[str, object]] = None,
) -> tuple[bool, str]:
    try:
        import django
        from django.conf import settings
        from django.core.management import call_command
        from django.db import connections

        django.setup()
        if restored_config is not None:
            settings.DATABASES[database_alias] = restored_config
        connections.close_all()
        connections[database_alias].cursor().execute("SELECT 1")
        call_command(
            "migrate",
            database=database_alias,
            check=True,
            interactive=False,
            verbosity=0,
        )
        return True, "connectivity passed and migration state is consistent"
    except Exception as exc:
        return (
            False,
            f"{exc.__class__.__name__}: migration or connectivity check failed",
        )


def validate_replica_configuration(report: ValidationReport) -> None:
    try:
        import django
        from django.db import connections

        django.setup()
        for alias in ("replica", "read_replica"):
            if alias not in connections:
                continue
            try:
                with connections[alias].cursor() as cursor:
                    cursor.execute("SELECT 1")
                report.add(
                    f"Database availability: {alias}",
                    True,
                    "configured alias accepted a read-only availability query",
                )
            except Exception:
                report.add(
                    f"Database availability: {alias}",
                    False,
                    "configured database alias is unavailable",
                )
    except Exception as exc:
        report.add(
            "Database availability",
            False,
            f"Django database initialization failed: {exc.__class__.__name__}",
        )


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=None,
        help="optional directory for temporary backup and restore files",
    )
    args = parser.parse_args(argv)

    report = ValidationReport()
    work_dir = (
        Path(args.work_dir)
        if args.work_dir
        else Path(tempfile.mkdtemp(prefix="dr-drill-"))
    )
    work_dir.mkdir(parents=True, exist_ok=True)

    try:
        os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
        import django
        from django.conf import settings

        django.setup()
        database = settings.DATABASES.get("default")
        if not database:
            raise DrillError("Django DATABASES['default'] is missing")
        engine = str(database.get("ENGINE") or "")

        validate_encryption_configuration(report)
        validate_replica_configuration(report)

        if "sqlite" in engine:
            source_path = Path(database["NAME"])
            sqlite_report = validate_sqlite_database(
                source_path,
                work_dir / "source.sqlite3.backup",
                work_dir / "restored.sqlite3",
            )
            report.checks.extend(sqlite_report.checks)

            from django.conf import settings as django_settings

            original_name = django_settings.DATABASES["default"]["NAME"]
            django_settings.DATABASES["default"]["NAME"] = str(
                work_dir / "restored.sqlite3"
            )
            try:
                passed, detail = run_migration_check()
            finally:
                django_settings.DATABASES["default"]["NAME"] = original_name
            report.add("SQLite isolated migration check", passed, detail)
        elif _postgres_engine(engine):
            pg_report, _ = validate_postgres_database(
                database,
                work_dir / "source-postgresql.dump",
            )
            report.checks.extend(pg_report.checks)
        else:
            raise DrillError(f"Unsupported database engine: {engine or 'missing'}")
    except DrillError as exc:
        report.add("Disaster recovery drill", False, str(exc))
    except Exception as exc:
        report.add(
            "Disaster recovery drill",
            False,
            f"unexpected {exc.__class__.__name__}: {str(exc)[:300]}",
        )
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)

    report.print()
    return 1 if report.failed() else 0


if __name__ == "__main__":
    raise SystemExit(main())
