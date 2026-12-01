import base64
import sqlite3
from pathlib import Path

import pytest

from scripts.ci import dr_restore_drill as drill


def test_sqlite_native_backup_restore_and_validation(tmp_path):
    source = tmp_path / "source.sqlite3"
    connection = sqlite3.connect(source)
    connection.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY, value TEXT)")
    connection.execute("CREATE INDEX idx_sample_value ON sample(value)")
    connection.execute("INSERT INTO sample(value) VALUES ('ok')")
    connection.commit()
    connection.close()

    report = drill.validate_sqlite_database(
        source,
        tmp_path / "backup.sqlite3",
        tmp_path / "restored.sqlite3",
    )

    assert not report.failed()
    assert "SQLite integrity" in dict(
        (name, passed) for name, passed, _ in report.checks
    )


def test_corrupt_sqlite_backup_is_detected(tmp_path):
    source = tmp_path / "source.sqlite3"
    connection = sqlite3.connect(source)
    connection.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY)")
    connection.commit()
    connection.close()

    corrupt = tmp_path / "corrupt.sqlite3"
    corrupt.write_bytes(b"not a sqlite database")
    restored = tmp_path / "restored.sqlite3"

    source_db = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    try:
        integrity = source_db.execute("PRAGMA integrity_check").fetchone()[0]
        assert integrity == "ok"
    finally:
        source_db.close()

    with pytest.raises(sqlite3.DatabaseError):
        drill.restore_sqlite_backup(corrupt, restored)


def test_sqlite_temp_files_are_cleaned_by_caller(tmp_path):
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    source = tmp_path / "source.sqlite3"
    connection = sqlite3.connect(source)
    connection.execute("CREATE TABLE sample (id INTEGER PRIMARY KEY)")
    connection.commit()
    connection.close()

    drill.validate_sqlite_database(
        source,
        work_dir / "backup.sqlite3",
        work_dir / "restored.sqlite3",
    )
    for path in work_dir.iterdir():
        path.unlink()
    work_dir.rmdir()
    assert not work_dir.exists()


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("", False),
        ("short", False),
        ("x" * 50, True),
    ],
)
def test_secret_key_validation(key, expected):
    passed, _ = drill.validate_secret_key(key)
    assert passed is expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", False),
        ("not-base64!", False),
        (base64.urlsafe_b64encode(b"x" * 31).decode(), False),
        (base64.urlsafe_b64encode(b"x" * 32).decode(), True),
        (
            ",".join(
                [
                    base64.urlsafe_b64encode(b"a" * 32).decode(),
                    base64.urlsafe_b64encode(b"b" * 32).decode(),
                ]
            ),
            True,
        ),
    ],
)
def test_field_encryption_key_validation(raw, expected):
    passed, _ = drill.validate_field_encryption_key(raw)
    assert passed is expected


def test_postgres_dump_failure(monkeypatch, tmp_path):
    def fail(*args, **kwargs):
        raise drill.DrillError("pg_dump failed")

    monkeypatch.setattr(drill, "_postgres_dump", fail)
    report, restored = drill.validate_postgres_database(
        {
            "HOST": "127.0.0.1",
            "PORT": 5432,
            "USER": "source",
            "PASSWORD": "unused",
            "NAME": "source",
        },
        tmp_path / "source.dump",
    )
    assert report.failed()
    assert restored is None


def test_postgres_container_cleanup_on_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(drill, "_postgres_dump", lambda source, path: path.touch())
    monkeypatch.setattr(
        drill,
        "start_postgres_container",
        lambda name: (_ for _ in ()).throw(drill.DrillError("Docker unavailable")),
    )
    cleaned = []
    monkeypatch.setattr(
        drill,
        "cleanup_postgres_container",
        lambda name: cleaned.append(name),
    )

    report, restored = drill.validate_postgres_database(
        {"HOST": "127.0.0.1", "PORT": 5432, "USER": "u", "PASSWORD": "p", "NAME": "db"},
        tmp_path / "source.dump",
    )
    assert report.failed()
    assert restored is None
    assert len(cleaned) == 1


def test_cleanup_docker_container_uses_explicit_name(monkeypatch):
    calls = []

    class Completed:
        returncode = 0
        stderr = ""
        stdout = ""

    def fake_run(command, **kwargs):
        calls.append(command)
        return Completed()

    monkeypatch.setattr(drill.subprocess, "run", fake_run)
    drill.cleanup_postgres_container("dr-restore-test")
    assert calls == [["docker", "rm", "-f", "dr-restore-test"]]
