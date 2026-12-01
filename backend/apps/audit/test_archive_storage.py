import hashlib
import json
from datetime import timedelta

import pytest
from django.core.files.storage import FileSystemStorage
from django.utils import timezone

from apps.audit.archive_storage import ArchiveVerificationError
from apps.audit.chain import verify_chain
from apps.audit.models import AuditEvent
from apps.audit.tasks import archive_audit_events

pytestmark = pytest.mark.django_db


@pytest.fixture
def archive_dir(settings, tmp_path):
    settings.AUDIT_RETENTION_DAYS = 30
    settings.AUDIT_ARCHIVE_DIR = tmp_path
    return tmp_path


def make_old_events(count):
    for number in range(count):
        AuditEvent._default_manager.create(
            action="created",
            resource_type="test.archive",
            resource_id=str(number),
            created_at=timezone.now() - timedelta(days=60, minutes=count - number),
        )


def old_events():
    return AuditEvent._default_manager.filter(resource_type="test.archive")


def test_each_batch_has_a_manifest_matching_its_archive(settings, archive_dir):
    settings.AUDIT_ARCHIVE_BATCH_SIZE = 2
    make_old_events(5)

    assert archive_audit_events() == 5

    archives = list(archive_dir.glob("*.json"))
    assert len(archives) == 3
    total = 0
    for archive in archives:
        manifest = json.loads(archive.with_suffix(".manifest").read_text())
        content = archive.read_bytes()
        rows = json.loads(content)
        assert manifest["archive"] == archive.name
        assert manifest["sha256"] == hashlib.sha256(content).hexdigest()
        assert manifest["bytes"] == len(content)
        assert manifest["events"] == len(rows)
        assert manifest["first_sequence"] == min(row["sequence"] for row in rows)
        assert manifest["last_sequence"] == max(row["sequence"] for row in rows)
        total += len(rows)
    assert total == 5
    assert verify_chain(AuditEvent).ok


def test_failed_upload_deletes_nothing_and_a_retry_succeeds(archive_dir, monkeypatch):
    make_old_events(2)
    with monkeypatch.context() as patched:

        def fail(self, name, content, max_length=None):
            raise OSError("storage unavailable")

        patched.setattr(FileSystemStorage, "save", fail)
        with pytest.raises(OSError):
            archive_audit_events()
    assert old_events().count() == 2

    assert archive_audit_events() == 2
    assert old_events().count() == 0


def test_checksum_mismatch_keeps_the_rows(archive_dir, monkeypatch):
    make_old_events(2)
    save = FileSystemStorage._save

    def truncate(self, name, content):
        saved = save(self, name, content)
        with open(self.path(saved), "wb") as handle:
            handle.write(b"[")
        return saved

    monkeypatch.setattr(FileSystemStorage, "_save", truncate)
    with pytest.raises(ArchiveVerificationError):
        archive_audit_events()
    assert old_events().count() == 2


def test_failure_in_a_later_batch_keeps_only_unverified_rows(
    settings, archive_dir, monkeypatch
):
    settings.AUDIT_ARCHIVE_BATCH_SIZE = 2
    make_old_events(4)
    save = FileSystemStorage.save
    calls = []

    def fail_on_second_archive(self, name, content, max_length=None):
        calls.append(name)
        if len(calls) > 2:  # first batch writes an archive and a manifest
            raise OSError("storage unavailable")
        return save(self, name, content, max_length)

    monkeypatch.setattr(FileSystemStorage, "save", fail_on_second_archive)
    with pytest.raises(OSError):
        archive_audit_events()

    # The oldest batch is done, the newer one is untouched.
    assert sorted(old_events().values_list("resource_id", flat=True)) == ["2", "3"]


def test_dry_run_writes_and_deletes_nothing(archive_dir):
    make_old_events(3)

    assert archive_audit_events(dry_run=True) == 3

    assert old_events().count() == 3
    assert not list(archive_dir.iterdir())
