# pyright: reportAttributeAccessIssue=false
"""Abandoned resumable uploads expire through a scheduled task (issue #3749)."""

import hashlib
from datetime import timedelta

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.utils import timezone
from django_q.models import Schedule
from rest_framework.test import APIClient

from apps.uploads.models import ResumableUpload
from apps.uploads.resumable import temp_path
from apps.uploads.tasks import expire_resumable_uploads

User = get_user_model()
BASE = "/api/uploads/resumable/"
CHUNK = b"first chunk of a"


@pytest.fixture(autouse=True)
def quarantine(settings, tmp_path):
    settings.UPLOAD_QUARANTINE_ROOT = tmp_path / "quarantine"


@pytest.fixture
def client(db):
    owner = User.objects.create_user(
        username="expiry-owner", email="expiry@example.com", password="pw-123456"
    )
    api = APIClient()
    api.force_authenticate(user=owner)
    return api


def started_session(client) -> ResumableUpload:
    created = client.post(
        BASE,
        {"filename": "notes.txt", "total_size": 40, "chunk_size": len(CHUNK)},
        format="json",
    )
    session_id = created.json()["session_id"]
    response = client.patch(
        f"{BASE}{session_id}/",
        data=CHUNK,
        content_type="application/octet-stream",
        HTTP_UPLOAD_OFFSET="0",
        HTTP_X_CHUNK_SHA256=hashlib.sha256(CHUNK).hexdigest(),
    )
    assert response.status_code == 200
    return ResumableUpload.objects.get(pk=session_id)


def push_deadline_into_the_past(upload: ResumableUpload) -> None:
    ResumableUpload.objects.filter(pk=upload.pk).update(
        expires_at=timezone.now() - timedelta(minutes=1)
    )


@pytest.mark.django_db
def test_task_expires_abandoned_sessions_and_deletes_their_data(client):
    abandoned = started_session(client)
    active = started_session(client)
    push_deadline_into_the_past(abandoned)

    summary = expire_resumable_uploads()

    assert summary == {"expired": 1, "files_removed": 1}
    abandoned.refresh_from_db()
    active.refresh_from_db()
    assert abandoned.status == ResumableUpload.Status.EXPIRED
    assert not temp_path(abandoned).exists()
    assert active.status == ResumableUpload.Status.IN_PROGRESS
    assert temp_path(active).read_bytes() == CHUNK

    # A second run finds nothing left to do.
    assert expire_resumable_uploads() == {"expired": 0, "files_removed": 0}

    response = client.get(f"{BASE}{abandoned.pk}/")
    assert response.json()["status"] == "expired"


@pytest.mark.django_db
def test_session_past_its_deadline_is_refused_before_the_sweep_runs(client):
    upload = started_session(client)
    push_deadline_into_the_past(upload)

    state = client.get(f"{BASE}{upload.pk}/")
    chunk = client.patch(
        f"{BASE}{upload.pk}/",
        data=b"x",
        content_type="application/octet-stream",
        HTTP_UPLOAD_OFFSET=str(len(CHUNK)),
        HTTP_X_CHUNK_SHA256=hashlib.sha256(b"x").hexdigest(),
    )
    finalize = client.post(f"{BASE}{upload.pk}/finalize/")

    assert state.json()["status"] == "expired"
    assert chunk.status_code == 410
    assert chunk.json()["code"] == "expired"
    assert finalize.status_code == 410


@pytest.mark.django_db
def test_every_accepted_chunk_pushes_the_deadline_forward(client):
    upload = started_session(client)
    ResumableUpload.objects.filter(pk=upload.pk).update(
        expires_at=timezone.now() + timedelta(seconds=30)
    )
    second = b"nother chunk ..."
    client.patch(
        f"{BASE}{upload.pk}/",
        data=second,
        content_type="application/octet-stream",
        HTTP_UPLOAD_OFFSET=str(len(CHUNK)),
        HTTP_X_CHUNK_SHA256=hashlib.sha256(second).hexdigest(),
    )

    upload.refresh_from_db()
    assert upload.expires_at > timezone.now() + timedelta(hours=23)


@pytest.mark.django_db
def test_expiry_is_registered_as_a_django_q_schedule():
    config = apps.get_app_config("uploads")
    config.register_schedules()
    config.register_schedules()

    schedules = Schedule.objects.filter(name="expire-resumable-uploads")
    assert schedules.count() == 1
    schedule = schedules.get()
    assert schedule.func == "apps.uploads.tasks.expire_resumable_uploads"
    assert schedule.schedule_type == Schedule.MINUTES
    assert schedule.minutes == 15
