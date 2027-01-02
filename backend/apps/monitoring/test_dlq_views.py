# pyright: reportAttributeAccessIssue=false

from unittest.mock import MagicMock, patch

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.audit.models import AuditEvent
from apps.core.models import FailedTaskLedger

User = get_user_model()


@pytest.mark.django_db
class TestDeadLetterQueueViews:
    def setup_method(self):
        self.client = APIClient()
        self.admin = User.objects.create_superuser(
            username="dlq-admin", password="pw12345!", email="dlq-admin@example.com"
        )
        self.user = User.objects.create_user(
            username="dlq-user", password="pw12345!", email="dlq-user@example.com"
        )

    def create_entry(self, task_id, status=FailedTaskLedger.STATUS_DEAD):
        return FailedTaskLedger.objects.create(
            task_id=task_id,
            task_name="apps.core.tasks.example",
            status=status,
            exception_type="RuntimeError",
            exception_message="Task failed",
        )

    def test_endpoints_require_admin_access(self):
        self.create_entry("auth-check")
        list_url = "/api/admin/dlq/"
        replay_url = f"{list_url}auth-check/replay/"
        purge_url = f"{list_url}auth-check/purge/"

        assert self.client.get(list_url).status_code in (401, 403)

        self.client.force_authenticate(user=self.user)
        assert self.client.get(list_url).status_code == 403
        assert self.client.post(replay_url).status_code == 403
        assert self.client.post(purge_url).status_code == 403

    def test_list_defaults_to_dead_entries_and_validates_status(self):
        self.client.force_authenticate(user=self.admin)
        dead_entry = self.create_entry("dead-entry")
        self.create_entry("replayed-entry", FailedTaskLedger.STATUS_REPLAYED)

        response = self.client.get("/api/admin/dlq/")

        assert response.status_code == 200
        results = (
            response.data["results"]
            if isinstance(response.data, dict)
            else response.data
        )
        assert [row["task_id"] for row in results] == [dead_entry.task_id]
        assert self.client.get("/api/admin/dlq/?status=unknown").status_code == 400

    def test_replay_is_admin_only_and_cannot_be_repeated(self):
        self.client.force_authenticate(user=self.admin)
        entry = self.create_entry("replay-entry")
        task = MagicMock()
        task.apply_async.return_value.id = "replayed-task"

        with patch("apps.core.dlq.resolve_celery_task", return_value=task):
            response = self.client.post(f"/api/admin/dlq/{entry.task_id}/replay/")
            duplicate_response = self.client.post(
                f"/api/admin/dlq/{entry.task_id}/replay/"
            )

        assert response.status_code == 202
        assert response.data["replayed_task_id"] == "replayed-task"
        assert duplicate_response.status_code == 409
        task.apply_async.assert_called_once_with(args=[], kwargs={})
        entry.refresh_from_db()
        assert entry.status == FailedTaskLedger.STATUS_REPLAYED
        assert entry.replayed_count == 1
        assert AuditEvent.objects.filter(
            extra__operation="celery_dlq.replayed"
        ).exists()

    def test_purge_marks_dead_entry_and_audits_change(self):
        self.client.force_authenticate(user=self.admin)
        entry = self.create_entry("purge-entry")

        response = self.client.post(f"/api/admin/dlq/{entry.task_id}/purge/")

        assert response.status_code == 200
        entry.refresh_from_db()
        assert entry.status == FailedTaskLedger.STATUS_PURGED
        assert AuditEvent.objects.filter(extra__operation="celery_dlq.purged").exists()
        assert (
            self.client.post(f"/api/admin/dlq/{entry.task_id}/purge/").status_code
            == 409
        )
