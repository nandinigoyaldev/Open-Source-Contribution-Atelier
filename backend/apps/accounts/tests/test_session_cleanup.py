from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import pytest
from django.conf import settings
from django.contrib.sessions.models import Session
from django.db import close_old_connections, connection
from django.db.models import QuerySet
from django.utils import timezone

from apps.accounts.tasks import cleanup_expired_sessions


def make_session(key, expires):
    return Session.objects.create(session_key=key, session_data="", expire_date=expires)


@pytest.mark.django_db
def test_cleanup_batches_and_preserves_active_sessions(caplog):
    now = timezone.now()
    for number in range(3):
        make_session(f"expired-{number}", now - timedelta(days=1))
    make_session("active", now + timedelta(days=1))

    with caplog.at_level("INFO", logger="apps.accounts.tasks"):
        assert cleanup_expired_sessions(batch_size=2) == 2
    assert "Deleted 2 expired sessions" in caplog.text
    assert Session.objects.count() == 2
    assert cleanup_expired_sessions(batch_size=2) == 1
    assert cleanup_expired_sessions(batch_size=2) == 0
    assert list(Session.objects.values_list("session_key", flat=True)) == ["active"]


@pytest.mark.django_db
def test_session_extended_before_delete_is_preserved(monkeypatch):
    now = timezone.now()
    make_session("renewed", now - timedelta(seconds=1))
    original_delete = QuerySet._raw_delete

    def renew_then_delete(queryset, using):
        Session.objects.filter(pk="renewed").update(expire_date=now + timedelta(days=1))
        return original_delete(queryset, using)

    monkeypatch.setattr(QuerySet, "_raw_delete", renew_then_delete)
    assert cleanup_expired_sessions() == 0
    assert Session.objects.filter(pk="renewed").exists()


@pytest.mark.django_db(transaction=True)
def test_concurrent_cleanup():
    if connection.vendor != "postgresql":
        pytest.skip("Concurrency requires PostgreSQL row locking")
    now = timezone.now()
    for number in range(10):
        make_session(f"expired-{number}", now - timedelta(days=1))
    make_session("active", now + timedelta(days=1))
    barrier = Barrier(2)

    def run():
        close_old_connections()
        try:
            barrier.wait(timeout=10)
            return cleanup_expired_sessions(batch_size=10)
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        counts = list(pool.map(lambda _: run(), range(2)))
    assert sum(counts) == 10
    assert Session.objects.filter(session_key="active").exists()


@pytest.mark.django_db
def test_schedule_registration():
    from django_q.models import Schedule

    from apps.accounts.apps import AccountsConfig

    entry = settings.CELERY_BEAT_SCHEDULE["cleanup-expired-sessions"]
    assert entry["task"] == cleanup_expired_sessions.name
    assert entry["schedule"] == 300.0
    AccountsConfig.setup_initial_data(None, sender=None)
    schedule = Schedule.objects.get(name="purge-expired-sessions-daily")
    assert schedule.func == "apps.accounts.tasks.purge_expired_sessions_task"
    assert schedule.schedule_type == Schedule.DAILY
