# pyright: reportAttributeAccessIssue=false, reportIndexIssue=false
"""Resumable chunked uploads (issue #3749): offsets, resume, idempotency, checksums."""

import hashlib
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.uploads.models import ResumableUpload, UploadSession
from apps.uploads.resumable import temp_path

User = get_user_model()

PAYLOAD = b"chunked uploads survive flaky networks\n"  # 39 bytes
CHUNK = 16
BASE = "/api/uploads/resumable/"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture(autouse=True)
def quarantine(settings, tmp_path):
    root = tmp_path / "quarantine"
    settings.UPLOAD_QUARANTINE_ROOT = root
    return root


@pytest.fixture
def owner(db):
    return User.objects.create_user(
        username="resumable-owner", email="owner@example.com", password="pw-123456"
    )


@pytest.fixture
def client(owner):
    api = APIClient()
    api.force_authenticate(user=owner)
    return api


@pytest.fixture
def enqueue_scan():
    with patch("apps.uploads.resumable.enqueue_upload_scan") as mocked:
        yield mocked


def create(client, payload=PAYLOAD, filename="notes.txt", **extra):
    body = {"filename": filename, "total_size": len(payload), "chunk_size": CHUNK}
    body.update(extra)
    return client.post(BASE, body, format="json")


def send(client, session_id, offset, data, checksum=None):
    return client.patch(
        f"{BASE}{session_id}/",
        data=data,
        content_type="application/octet-stream",
        HTTP_UPLOAD_OFFSET=str(offset),
        HTTP_X_CHUNK_SHA256=checksum or sha(data),
    )


def send_all(client, session_id, payload=PAYLOAD, start=0):
    """Send every chunk from ``start`` to the end; returns the last response."""
    responses = [
        send(client, session_id, offset, payload[offset : offset + CHUNK])
        for offset in range(start, len(payload), CHUNK)
    ]
    assert [r.status_code for r in responses] == [200] * len(responses)
    return responses[-1]


def finalize(client, session_id):
    return client.post(f"{BASE}{session_id}/finalize/")


@pytest.mark.django_db
def test_create_reports_the_next_expected_offset(client):
    response = create(client)

    assert response.status_code == 201
    body = response.json()
    assert body["next_offset"] == 0
    assert body["status"] == "in_progress"
    assert body["chunk_size"] == CHUNK
    assert response["Upload-Offset"] == "0"


@pytest.mark.django_db
@pytest.mark.parametrize(
    "extra",
    [
        {"filename": "payload.php"},
        {"total_size": 0},
        {"total_size": 500 * 1024 * 1024},
        {"chunk_size": 64},
        {"sha256": "not-a-digest"},
        {"upload_type": "nope"},
    ],
)
def test_create_rejects_invalid_metadata(client, settings, extra):
    settings.UPLOAD_RESUMABLE_MAX_CHUNK_SIZE = 32

    assert create(client, **extra).status_code == 400
    assert not ResumableUpload.objects.exists()


@pytest.mark.django_db
def test_resume_after_interruption_completes_the_upload(client, owner, enqueue_scan):
    session_id = create(client, sha256=sha(PAYLOAD)).json()["session_id"]
    assert send(client, session_id, 0, PAYLOAD[:CHUNK]).json()["next_offset"] == CHUNK

    # The connection drops while chunk 2 is being stored: the server wrote part of it
    # but never committed the new offset.
    upload = ResumableUpload.objects.get(pk=session_id)
    with temp_path(upload).open("ab") as handle:
        handle.write(b"half-a-chu")

    # After reconnecting, the client asks where to continue and resends from there.
    reconnected = APIClient()
    reconnected.force_authenticate(user=owner)
    state = reconnected.get(f"{BASE}{session_id}/")
    assert state.status_code == 200
    assert state.json()["next_offset"] == CHUNK
    assert state["Upload-Offset"] == str(CHUNK)

    last = send_all(reconnected, session_id, start=state.json()["next_offset"])
    assert last.json()["next_offset"] == len(PAYLOAD)
    assert last.json()["complete"] is True

    response = finalize(reconnected, session_id)

    assert response.status_code == 202, response.json()
    body = response.json()
    final = UploadSession.objects.get(pk=body["upload_id"])
    assert body["status"] == "completed"
    assert body["final_upload_id"] == str(final.pk)
    assert final.status == UploadSession.Status.QUARANTINED
    assert final.user == owner
    assert final.detected_mime_type == "text/plain"
    with open(final.quarantine_path, "rb") as stored:
        assert stored.read() == PAYLOAD
    assert not temp_path(upload).exists()
    enqueue_scan.assert_called_once_with(str(final.pk))


@pytest.mark.django_db
def test_duplicate_chunk_is_idempotent(client):
    session_id = create(client).json()["session_id"]
    first = PAYLOAD[:CHUNK]
    send(client, session_id, 0, first)
    send(client, session_id, CHUNK, PAYLOAD[CHUNK : 2 * CHUNK])

    # The response to chunk 1 was lost, so the client sends it again.
    response = send(client, session_id, 0, first)

    assert response.status_code == 200
    assert response.json()["duplicate"] is True
    assert response.json()["next_offset"] == 2 * CHUNK
    upload = ResumableUpload.objects.get(pk=session_id)
    assert upload.received_offset == 2 * CHUNK
    assert temp_path(upload).read_bytes() == PAYLOAD[: 2 * CHUNK]


@pytest.mark.django_db
def test_different_bytes_at_a_received_offset_conflict(client):
    session_id = create(client).json()["session_id"]
    send(client, session_id, 0, PAYLOAD[:CHUNK])

    response = send(client, session_id, 0, b"X" * CHUNK)

    assert response.status_code == 409
    assert response.json()["code"] == "chunk_conflict"
    assert response.json()["next_offset"] == CHUNK
    upload = ResumableUpload.objects.get(pk=session_id)
    assert temp_path(upload).read_bytes() == PAYLOAD[:CHUNK]


@pytest.mark.django_db
def test_chunk_checksum_mismatch_stores_nothing_and_can_be_retried(client):
    session_id = create(client).json()["session_id"]
    chunk = PAYLOAD[:CHUNK]

    response = send(client, session_id, 0, chunk, checksum=sha(b"corrupted"))

    assert response.status_code == 422
    assert response.json()["code"] == "checksum_mismatch"
    assert response.json()["next_offset"] == 0
    upload = ResumableUpload.objects.get(pk=session_id)
    assert upload.received_offset == 0
    assert not temp_path(upload).exists()

    retry = send(client, session_id, 0, chunk)
    assert retry.status_code == 200
    assert retry.json()["next_offset"] == CHUNK


@pytest.mark.django_db
def test_chunk_ahead_of_the_expected_offset_is_rejected(client):
    session_id = create(client).json()["session_id"]

    response = send(client, session_id, CHUNK, PAYLOAD[CHUNK : 2 * CHUNK])

    assert response.status_code == 409
    assert response.json()["code"] == "offset_mismatch"
    assert response["Upload-Offset"] == "0"


@pytest.mark.django_db
def test_chunk_rules(client):
    session_id = create(client).json()["session_id"]
    url = f"{BASE}{session_id}/"

    too_big = send(client, session_id, 0, b"a" * (CHUNK + 1))
    no_offset = client.patch(
        url,
        data=b"abc",
        content_type="application/octet-stream",
        HTTP_X_CHUNK_SHA256=sha(b"abc"),
    )
    no_checksum = client.patch(
        url,
        data=b"abc",
        content_type="application/octet-stream",
        HTTP_UPLOAD_OFFSET="0",
    )
    send(client, session_id, 0, PAYLOAD[:CHUNK])
    send(client, session_id, CHUNK, PAYLOAD[CHUNK : 2 * CHUNK])
    past_end = send(client, session_id, 2 * CHUNK, b"b" * CHUNK)

    assert too_big.status_code == 413
    assert no_offset.status_code == 400
    assert no_checksum.status_code == 400
    assert past_end.status_code == 400
    assert past_end.json()["code"] == "exceeds_total_size"


@pytest.mark.django_db
def test_finalize_requires_every_byte(client, enqueue_scan):
    session_id = create(client).json()["session_id"]
    send(client, session_id, 0, PAYLOAD[:CHUNK])

    response = finalize(client, session_id)

    assert response.status_code == 409
    assert response.json()["code"] == "incomplete"
    assert ResumableUpload.objects.get(pk=session_id).status == "in_progress"
    enqueue_scan.assert_not_called()


@pytest.mark.django_db
def test_finalize_rejects_a_whole_file_checksum_mismatch(client, enqueue_scan):
    session_id = create(client, sha256=sha(b"something else")).json()["session_id"]
    send_all(client, session_id)

    response = finalize(client, session_id)

    assert response.status_code == 422
    assert response.json()["code"] == "checksum_mismatch"
    upload = ResumableUpload.objects.get(pk=session_id)
    assert upload.status == ResumableUpload.Status.FAILED
    assert not temp_path(upload).exists()
    assert not UploadSession.objects.exists()
    enqueue_scan.assert_not_called()
    assert send(client, session_id, 0, PAYLOAD[:CHUNK]).status_code == 410


@pytest.mark.django_db
def test_finalize_runs_the_existing_upload_validators(client, quarantine, enqueue_scan):
    payload = b"plain notes\n" + b"<?php system($_GET['c']); ?>\n"
    session_id = create(client, payload=payload).json()["session_id"]
    send_all(client, session_id, payload=payload)

    response = finalize(client, session_id)

    assert response.status_code == 400
    assert response.json()["code"] == "validation_failed"
    assert ResumableUpload.objects.get(pk=session_id).status == "failed"
    assert not UploadSession.objects.exists()
    assert [p.name for p in quarantine.iterdir()] == ["resumable"]
    assert not any((quarantine / "resumable").iterdir())
    enqueue_scan.assert_not_called()


@pytest.mark.django_db
def test_finalize_twice_returns_the_same_upload(client, enqueue_scan):
    session_id = create(client).json()["session_id"]
    send_all(client, session_id)

    first = finalize(client, session_id)
    second = finalize(client, session_id)

    assert first.status_code == 202
    assert second.status_code == 200
    assert second.json()["final_upload_id"] == first.json()["upload_id"]
    assert UploadSession.objects.count() == 1
    enqueue_scan.assert_called_once()
    assert send(client, session_id, 0, PAYLOAD[:CHUNK]).status_code == 409


@pytest.mark.django_db
def test_sessions_are_private_to_their_owner(client, enqueue_scan):
    session_id = create(client).json()["session_id"]
    intruder = User.objects.create_user(
        username="resumable-intruder", email="intruder@example.com", password="pw-1"
    )
    other = APIClient()
    other.force_authenticate(user=intruder)

    assert other.get(f"{BASE}{session_id}/").status_code == 404
    assert send(other, session_id, 0, PAYLOAD[:CHUNK]).status_code == 404
    assert finalize(other, session_id).status_code == 404
    assert other.delete(f"{BASE}{session_id}/").status_code == 404
    assert ResumableUpload.objects.get(pk=session_id).received_offset == 0


@pytest.mark.django_db
def test_abort_deletes_the_temporary_data(client):
    session_id = create(client).json()["session_id"]
    send(client, session_id, 0, PAYLOAD[:CHUNK])
    upload = ResumableUpload.objects.get(pk=session_id)
    assert temp_path(upload).exists()

    response = client.delete(f"{BASE}{session_id}/")

    assert response.status_code == 204
    assert not temp_path(upload).exists()
    assert not ResumableUpload.objects.filter(pk=session_id).exists()


@pytest.mark.django_db
def test_lost_temporary_data_fails_the_session_instead_of_zero_filling(client):
    session_id = create(client).json()["session_id"]
    send(client, session_id, 0, PAYLOAD[:CHUNK])
    temp_path(ResumableUpload.objects.get(pk=session_id)).unlink()

    response = send(client, session_id, CHUNK, PAYLOAD[CHUNK : 2 * CHUNK])

    assert response.status_code == 410
    assert response.json()["code"] == "data_lost"
    assert ResumableUpload.objects.get(pk=session_id).status == "failed"


@pytest.mark.django_db
def test_unfinished_sessions_per_user_are_capped(client, settings):
    settings.UPLOAD_RESUMABLE_MAX_ACTIVE_PER_USER = 1
    assert create(client).status_code == 201

    response = create(client)

    assert response.status_code == 429
    assert response.json()["code"] == "too_many_sessions"
