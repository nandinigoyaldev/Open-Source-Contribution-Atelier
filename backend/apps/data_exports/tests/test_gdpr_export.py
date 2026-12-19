"""GDPR export (#3758): profile, progress, notes, submissions and journal, isolation, audit."""

# The Django and DRF stubs in use do not know ``objects``, ``status_code`` or literal field
# defaults; the code is valid.
# pyright: reportAttributeAccessIssue=false, reportArgumentType=false

import csv
import io
import json
from datetime import date

import pytest
from rest_framework.test import APIClient

from apps.audit.models import AuditEvent
from apps.content.models import Lesson
from apps.data_exports import datasets, runner
from apps.data_exports.models import ExportJob
from apps.learning_journal.models import JournalEntry, WeeklyReflection
from apps.notes.models import Note
from apps.progress.models import CodeSubmission, LessonProgress


@pytest.fixture(autouse=True)
def export_env(settings, tmp_path):
    settings.EXPORT_ROOT = str(tmp_path / "exports")
    settings.EXPORT_MAX_ACTIVE_PER_USER = 2
    settings.CELERY_TASK_ALWAYS_EAGER = False


@pytest.fixture
def other_user(django_user_model):
    return django_user_model.objects.create_user(
        username="other-gdpr", email="other-gdpr@example.com", password="x"
    )


@pytest.fixture
def client(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


def run_export(user, key, fmt="ndjson"):
    job = ExportJob.objects.create(user=user, dataset=key, file_format=fmt)
    runner.run_job(job.id)
    job.refresh_from_db()
    assert job.status == ExportJob.COMPLETED, job.error
    text = (runner.export_root() / job.file_name).read_text(encoding="utf-8")
    if fmt == "ndjson":
        return job, [json.loads(line) for line in text.splitlines()]
    return job, list(csv.DictReader(io.StringIO(text)))


@pytest.fixture
def seeded(user, other_user):
    lesson = Lesson.objects.create(title="L", slug="l-gdpr", content="c")
    for u, tag in ((user, "mine"), (other_user, "theirs")):
        Note.objects.create(
            user=u, title=f"note-{tag}", encrypted_content="enc", iv="iv"
        )
        LessonProgress.objects.create(user=u, lesson=lesson, completed=True)
        CodeSubmission.objects.create(
            user=u, title=f"sub-{tag}", code_snippet=f"print('{tag}')"
        )
        JournalEntry.objects.create(
            user=u, date=date(2026, 1, 1), title=f"j-{tag}", what_i_learned=tag
        )
        WeeklyReflection.objects.create(
            user=u, week_start=date(2025, 12, 29), summary=f"w-{tag}"
        )
    return lesson


@pytest.mark.django_db
class TestCompleteness:
    @pytest.mark.parametrize(
        "key,field,expected",
        [
            ("notes", "title", "note-mine"),
            ("code_submissions", "title", "sub-mine"),
            ("journal_entries", "title", "j-mine"),
            ("weekly_reflections", "summary", "w-mine"),
        ],
    )
    def test_each_dataset_holds_only_my_rows(self, user, seeded, key, field, expected):
        _, rows = run_export(user, key)
        assert [r[field] for r in rows] == [expected]
        assert all("theirs" not in json.dumps(r) for r in rows)

    def test_progress_is_exported_for_me_only(self, user, other_user, seeded):
        _, rows = run_export(user, "lesson_progress")
        assert len(rows) == 1 and rows[0]["user_id"] == user.id

    def test_account_export_is_my_row_without_secrets(self, user, other_user):
        _, rows = run_export(user, "account")
        assert len(rows) == 1
        row = rows[0]
        assert row["id"] == user.id and row["email"] == user.email
        assert not {"password", "is_superuser", "is_staff"} & set(row)
        assert user.password not in json.dumps(row)

    def test_profile_export_has_no_tokens(self, user):
        profile = user.user_profile
        profile.github_access_token = "ghp_supersecret"
        profile.google_oauth_token = "ya29.supersecret"
        profile.bio = "hello"
        profile.save()
        job, rows = run_export(user, "profile")
        raw = (runner.export_root() / job.file_name).read_text(encoding="utf-8")
        assert "supersecret" not in raw
        assert rows[0]["bio"] == "hello"
        forbidden = {
            "github_access_token",
            "github_access_token_hash",
            "google_oauth_token",
            "google_oauth_token_hash",
            "jwt_token_version",
        }
        assert not forbidden & set(rows[0])

    def test_every_dataset_column_is_a_real_column_and_never_a_secret(self, db):
        for ds in datasets.all_datasets():
            names = {f.attname for f in ds.model._meta.concrete_fields}
            assert set(ds.columns) <= names
            for column in ds.columns:
                lowered = column.lower()
                assert lowered != "password", (ds.key, column)
                assert not lowered.endswith(("_token", "_token_hash")), (ds.key, column)

    def test_csv_format_works_for_the_new_datasets(self, user, seeded):
        _, rows = run_export(user, "journal_entries", fmt="csv")
        assert rows[0]["title"] == "j-mine"

    def test_the_documentation_lists_the_new_datasets(self, client):
        body = client.get("/api/exports/documentation/").json()
        for key in ("account", "profile", "journal_entries", "weekly_reflections"):
            assert key in body["datasets"]
        assert "password" not in body["datasets"]["account"]["columns"]


@pytest.mark.django_db
class TestAudit:
    def events(self, job):
        return list(
            AuditEvent.objects.filter(
                resource_type="export_job", resource_id=str(job.id)
            ).order_by("created_at", "id")
        )

    def test_request_completion_and_download_are_audited(self, client, user, seeded):
        res = client.post("/api/exports/", {"dataset": "notes", "format": "csv"})
        assert res.status_code == 202
        job = ExportJob.objects.get(pk=res.json()["id"])
        runner.run_job(job.id)
        assert client.get(f"/api/exports/{job.id}/download/").status_code == 200
        ops = [e.extra["operation"] for e in self.events(job)]
        assert ops == ["requested", "completed", "downloaded"]

    def test_audit_events_carry_no_content_or_contact_details(
        self, client, user, seeded
    ):
        res = client.post("/api/exports/", {"dataset": "notes", "format": "csv"})
        job = ExportJob.objects.get(pk=res.json()["id"])
        runner.run_job(job.id)
        job.refresh_from_db()
        assert job.file_name
        blob = json.dumps([e.extra for e in self.events(job)])
        for secret in (user.email, user.username, "note-mine", job.file_name):
            assert secret not in blob

    def test_a_cancelled_export_is_audited(self, client, user, seeded):
        res = client.post("/api/exports/", {"dataset": "notes", "format": "csv"})
        job_id = res.json()["id"]
        ExportJob.objects.filter(pk=job_id).update(status=ExportJob.QUEUED)
        client.post(f"/api/exports/{job_id}/cancel/")
        job = ExportJob.objects.get(pk=job_id)
        assert "cancelled" in [e.extra["operation"] for e in self.events(job)]

    def test_a_failed_export_is_audited(self, user, seeded, monkeypatch):
        monkeypatch.setattr(runner, "max_bytes", lambda: 10)
        job = ExportJob.objects.create(user=user, dataset="notes", file_format="csv")
        runner.run_job(job.id)
        job.refresh_from_db()
        assert job.status == ExportJob.FAILED
        assert [e.extra["operation"] for e in self.events(job)] == ["failed"]


@pytest.mark.django_db
class TestOwnershipAndLimits:
    def test_another_user_cannot_download_my_export(
        self, client, user, other_user, seeded
    ):
        res = client.post("/api/exports/", {"dataset": "notes", "format": "csv"})
        job = ExportJob.objects.get(pk=res.json()["id"])
        runner.run_job(job.id)
        intruder = APIClient()
        intruder.force_authenticate(other_user)
        assert intruder.get(f"/api/exports/{job.id}/download/").status_code == 404
        assert intruder.get(f"/api/exports/{job.id}/").status_code == 404

    def test_anonymous_requests_are_rejected(self, db):
        assert APIClient().post("/api/exports/", {"dataset": "notes"}).status_code in (
            401,
            403,
        )

    def test_a_repeated_request_returns_the_same_job(self, client, user, seeded):
        first = client.post("/api/exports/", {"dataset": "journal_entries"})
        second = client.post("/api/exports/", {"dataset": "journal_entries"})
        assert first.status_code == 202 and second.status_code == 200
        assert first.json()["id"] == second.json()["id"]
        assert ExportJob.objects.filter(user=user).count() == 1

    def test_active_exports_are_rate_limited(self, client, user, seeded):
        statuses = [
            client.post("/api/exports/", {"dataset": key}).status_code
            for key in ("notes", "profile", "account")
        ]
        assert statuses == [202, 202, 429]
