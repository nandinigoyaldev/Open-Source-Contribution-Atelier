"""
Where audit archives are written, and the checks that must pass before the
archived rows may be deleted.

A deployment that configures an ``audit_archive`` entry in ``STORAGES`` gets
that backend. Otherwise archives go to ``AUDIT_ARCHIVE_DIR`` on local disk.
"""

import hashlib
import json
from typing import Any, Dict

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage, Storage, storages

STORAGE_ALIAS = "audit_archive"


class ArchiveVerificationError(RuntimeError):
    """The stored archive does not match what was written."""


def get_archive_storage() -> Storage:
    if STORAGE_ALIAS in settings.STORAGES:
        return storages[STORAGE_ALIAS]
    directory = getattr(
        settings, "AUDIT_ARCHIVE_DIR", settings.BASE_DIR / "archives" / "audit"
    )
    # Owner-only: the files name actors and targets.
    return FileSystemStorage(
        location=str(directory),
        file_permissions_mode=0o600,
        directory_permissions_mode=0o700,
    )


def location_of(storage: Storage, name: str) -> str:
    """The full path for local storage, the object name for remote storage."""
    try:
        return storage.path(name)
    except NotImplementedError:
        return name


def write_verified(storage: Storage, name: str, content: bytes) -> str:
    """
    Store ``content`` under ``name``, read it back and compare checksums.
    Returns the SHA-256 hex digest. Never overwrites an existing object.
    """
    if storage.exists(name):
        raise FileExistsError(f"Audit archive already exists: {name}")
    saved_name = storage.save(name, ContentFile(content))
    if saved_name != name:
        raise ArchiveVerificationError(
            f"Audit archive was stored as {saved_name} instead of {name}"
        )
    expected = hashlib.sha256(content).hexdigest()
    with storage.open(name, "rb") as stored:
        actual = hashlib.sha256(stored.read()).hexdigest()
    if actual != expected:
        raise ArchiveVerificationError(
            f"Checksum mismatch for audit archive {name}: nothing was deleted"
        )
    return expected


def write_archive(
    storage: Storage, name: str, content: bytes, details: Dict[str, Any]
) -> None:
    """Write an archive and its manifest, verifying both."""
    digest = write_verified(storage, name, content)
    manifest = {"archive": name, "sha256": digest, "bytes": len(content), **details}
    # Not ".json", so a listing of archives does not pick up manifests.
    manifest_name = name.rsplit(".", 1)[0] + ".manifest"
    write_verified(
        storage, manifest_name, json.dumps(manifest, indent=2).encode("utf-8")
    )
