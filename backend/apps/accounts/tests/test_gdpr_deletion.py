"""GDPR account deletion (#3758): grace period, purge coverage, audit without personal data."""

# The Django and DRF stubs in use do not know ``objects``, ``status_code`` or literal field
# defaults; the code is valid.
# pyright: reportAttributeAccessIssue=false, reportArgumentType=false

import json
from datetime import date, timedelta

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import PROTECT
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import deletion_service as svc
from apps.accounts.models import AccountDeletionRequest
from apps.accounts.tasks import process_scheduled_account_deletions
from apps.audit.models import AuditEvent
from apps.content.models import Lesson
from apps.data_exports.models import ExportJob
from apps.learning_journal.models import JournalEntry
from apps.notes.models import Note
from apps.progress.models import CodeSubmission, LessonProgress

User = get_user_model()
TARGET = svc.AUDIT_TARGET_TYPE


@pytest.fixture
def victim(db):
    return User.objects.create_user(
        username="gdpr-victim", email="victim@example.com", password="pw-12345"
    )


@pytest.fixture
def bystander(db):
    return User.objects.create_user(
        username="gdpr-bystander", email="bystander@example.com", password="pw-12345"
    )


@pytest.fixture
def populated(victim, bystander):
    lesson = Lesson.objects.create(title="L", slug="l-del", content="c")
    for u in (victim, bystander):
        Note.objects.create(user=u, title="n", encrypted_content="e", iv="i")
        LessonProgress.objects.create(user=u, lesson=lesson)
        CodeSubmission.objects.create(user=u, title="s", code_snippet="x")
        JournalEntry.objects.create(user=u, date=date(2026, 1, 1), what_i_learned="x")
        ExportJob.objects.create(user=u, dataset="notes")
    return lesson


def events(operation=None):
    qs = AuditEvent.objects.filter(resource_type=TARGET)
    rows = list(qs.order_by("created_at", "id"))
    if operation:
        rows = [e for e in rows if e.extra["operation"] == operation]
    return rows


@pytest.mark.django_db
class TestGracePeriod:
    def test_requesting_deletion_schedules_it_and_keeps_the_account(self, victim):
        c = APIClient()
        c.force_authenticate(victim)
        res = c.post("/api/auth/me/delete/", {"reason": "bye"})
        assert res.status_code == 202
        req = AccountDeletionRequest.objects.get(user=victim)
        assert req.status == "pending"
        assert req.scheduled_for - timezone.now() > timedelta(days=6)
        assert User.objects.filter(pk=victim.pk).exists()

    def test_the_status_is_visible_to_the_user(self, victim):
        c = APIClient()
        c.force_authenticate(victim)
        c.post("/api/auth/me/delete/")
        preview = c.get("/api/auth/me/delete/preview/").json()
        assert preview["pending_request"]["status"] == "pending"
        assert preview["grace_period_days"] == svc.DEFAULT_GRACE_PERIOD_DAYS

    def test_nothing_is_purged_before_the_grace_period_ends(self, victim, populated):
        svc.schedule_account_deletion(victim)
        result = svc.process_scheduled_deletions()
        assert result["total"] == 0
        assert Note.objects.filter(user=victim).exists()

    def test_cancelling_keeps_everything_and_is_idempotent(self, victim, populated):
        svc.schedule_account_deletion(victim, grace_period_days=0)
        assert svc.cancel_account_deletion(victim) is True
        assert svc.cancel_account_deletion(victim) is False
        assert svc.process_scheduled_deletions()["total"] == 0
        assert Note.objects.filter(user=victim).exists()
        assert [e.extra["operation"] for e in events()] == ["scheduled", "cancelled"]

    def test_requesting_twice_leaves_one_pending_request(self, victim):
        svc.schedule_account_deletion(victim)
        svc.schedule_account_deletion(victim)
        pending = AccountDeletionRequest.objects.filter(user=victim, status="pending")
        assert pending.count() == 1

    def test_the_cancel_endpoint(self, victim):
        c = APIClient()
        c.force_authenticate(victim)
        assert c.post("/api/auth/me/delete/cancel/").status_code == 404
        c.post("/api/auth/me/delete/")
        assert c.post("/api/auth/me/delete/cancel/").status_code == 200

    def test_deletion_endpoints_need_a_login(self, db):
        assert APIClient().post("/api/auth/me/delete/").status_code in (401, 403)


@pytest.mark.django_db
class TestPurge:
    def expire(self, user):
        svc.schedule_account_deletion(user)
        AccountDeletionRequest.objects.filter(user=user).update(
            scheduled_for=timezone.now() - timedelta(minutes=1)
        )

    def test_an_expired_request_purges_the_account_and_all_its_rows(
        self, victim, bystander, populated
    ):
        self.expire(victim)
        out = process_scheduled_account_deletions()
        assert out == {"total": 1, "succeeded": 1, "failed": 0, "blocked": 0}
        assert not User.objects.filter(pk=victim.pk).exists()
        for model in (Note, LessonProgress, CodeSubmission, JournalEntry, ExportJob):
            assert not model.objects.filter(user_id=victim.pk).exists(), model
        assert not AccountDeletionRequest.objects.filter(user_id=victim.pk).exists()

    def test_other_users_are_untouched(self, victim, bystander, populated):
        self.expire(victim)
        process_scheduled_account_deletions()
        for model in (Note, LessonProgress, CodeSubmission, JournalEntry, ExportJob):
            assert model.objects.filter(user=bystander).count() == 1, model
        assert User.objects.filter(pk=bystander.pk).exists()

    def test_running_the_purge_twice_is_safe(self, victim, populated):
        self.expire(victim)
        process_scheduled_account_deletions()
        assert process_scheduled_account_deletions()["total"] == 0
        svc.execute_account_deletion(None)

    def test_every_foreign_key_to_the_account_is_covered_by_the_purge(self, victim):
        """
        A new model that points at the user with on_delete=PROTECT would make the purge fail
        and leave personal data behind. Fail here, so the author adds handling in
        execute_account_deletion first.
        """
        protected = [
            f"{rel.related_model._meta.label}.{rel.field.name}"
            for rel in User._meta.related_objects
            if getattr(rel.field.remote_field, "on_delete", None) is PROTECT
        ]
        assert protected == []
        svc.purge_footprint(victim)  # raises ProtectedError if a relation blocks it

    def test_the_footprint_lists_every_table_holding_the_users_rows(
        self, victim, populated
    ):
        footprint = svc.purge_footprint(victim)
        for label in (
            "notes.Note",
            "progress.LessonProgress",
            "progress.CodeSubmission",
            "learning_journal.JournalEntry",
            "data_exports.ExportJob",
            "accounts.UserProfile",
            settings.AUTH_USER_MODEL,
        ):
            assert footprint.get(label, 0) >= 1, label

    def test_a_blocked_account_is_not_purged(self, victim):
        from apps.organizations.models import Organization, OrganizationMembership

        self.expire(victim)
        org = Organization.objects.create(name="Owned")
        OrganizationMembership.objects.create(
            organization=org, user=victim, role=OrganizationMembership.ROLE_OWNER
        )
        out = process_scheduled_account_deletions()
        assert out["blocked"] == 1
        assert User.objects.filter(pk=victim.pk).exists()


@pytest.mark.django_db
class TestAudit:
    def test_the_whole_lifecycle_is_audited_without_personal_data(
        self, victim, populated
    ):
        svc.schedule_account_deletion(victim, reason="private reason text")
        AccountDeletionRequest.objects.update(
            scheduled_for=timezone.now() - timedelta(minutes=1)
        )
        process_scheduled_account_deletions()
        rows = events()
        assert [e.extra["operation"] for e in rows] == ["scheduled", "purged"]
        assert len({e.resource_id for e in rows}) == 1
        blob = json.dumps([e.extra for e in rows]) + "".join(
            f"{e.resource_id}{e.ip_address}{e.user_agent}" for e in rows
        )
        for personal in (
            "victim@example.com",
            "gdpr-victim",
            "private reason text",
            "victim",
        ):
            assert personal not in blob
        assert all(e.actor_id is None and e.actor_ref is None for e in rows)
        purged = rows[-1].extra["payload"]
        assert purged["via_grace_period"] is True
        assert purged["purged_rows"]["notes.Note"] == 1

    def test_the_audit_record_outlives_the_account(self, victim):
        svc.schedule_account_deletion(victim)
        svc.execute_account_deletion(victim)
        assert [e.extra["operation"] for e in events()][-1] == "purged"

    def test_an_audit_failure_does_not_block_the_deletion(self, victim, monkeypatch):
        import apps.audit.admin_events as admin_events

        def boom(**kwargs):
            raise RuntimeError("audit down")

        monkeypatch.setattr(admin_events, "write_event", boom)
        svc.execute_account_deletion(victim)
        assert not User.objects.filter(pk=victim.pk).exists()


def test_the_purge_is_scheduled():
    entry = settings.CELERY_BEAT_SCHEDULE["process-scheduled-account-deletions"]
    assert entry["task"] == "apps.accounts.tasks.process_scheduled_account_deletions"
