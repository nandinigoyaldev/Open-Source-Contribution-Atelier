# pyright: reportAttributeAccessIssue=false, reportIndexIssue=false
"""
Optimistic concurrency for journal entry edits (issue #3734).

Two tabs that read the same version must not silently overwrite each other: the
second save is refused with 409 and the server's entry, and the editor decides.
"""

from datetime import date

import pytest
from django.contrib.auth import get_user_model
from django.db.models import F
from django.urls import reverse
from rest_framework.test import APIClient

from apps.learning_journal.models import JournalEntry
from apps.learning_journal.views import JournalEntryDetailView

User = get_user_model()


@pytest.fixture
def author(db):
    return User.objects.create_user(username="journal-author", password="pw-123456")


@pytest.fixture
def entry(author):
    return JournalEntry.objects.create(
        user=author, date=date(2026, 12, 1), what_i_learned="First draft"
    )


def tab(user) -> APIClient:
    """One browser tab of the same signed-in user."""
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def url(entry) -> str:
    return reverse("learning_journal:entry-detail", args=[entry.pk])


def save(client, entry, text, version=None, **headers):
    body = {"what_i_learned": text}
    if version is not None:
        body["version"] = version
    return client.patch(url(entry), body, format="json", **headers)


@pytest.mark.django_db
def test_get_returns_the_version_and_an_etag(author, entry):
    response = tab(author).get(url(entry))

    assert response.status_code == 200
    assert response.data["version"] == 1
    assert response["ETag"] == '"1"'


@pytest.mark.django_db
def test_second_of_two_tabs_saving_the_same_version_gets_409(author, entry):
    tab_a, tab_b = tab(author), tab(author)
    read_a = tab_a.get(url(entry)).data["version"]
    read_b = tab_b.get(url(entry)).data["version"]

    first = save(tab_a, entry, "Tab A text", read_a)
    second = save(tab_b, entry, "Tab B text", read_b)

    assert first.status_code == 200
    assert first.data["version"] == 2
    assert first["ETag"] == '"2"'
    assert second.status_code == 409
    assert second.data["error"] == "conflict"
    assert second.data["client_version"] == 1
    assert second.data["server_version"] == 2
    assert second.data["server_data"]["what_i_learned"] == "Tab A text"
    assert second.data["server_data"]["version"] == 2
    assert second["ETag"] == '"2"'
    entry.refresh_from_db()
    assert (entry.what_i_learned, entry.version) == ("Tab A text", 2)


@pytest.mark.django_db
def test_keep_mine_saves_again_with_the_server_version(author, entry):
    tab_a, tab_b = tab(author), tab(author)
    save(tab_a, entry, "Tab A text", 1)
    conflict = save(tab_b, entry, "Tab B text", 1)

    retry = save(tab_b, entry, "Tab B text", conflict.data["server_version"])

    assert retry.status_code == 200
    assert retry.data["version"] == 3
    entry.refresh_from_db()
    assert (entry.what_i_learned, entry.version) == ("Tab B text", 3)


@pytest.mark.django_db
def test_version_is_compared_in_the_database_not_on_the_earlier_read(
    author, entry, monkeypatch
):
    """A save that lands between this request's read and its write still wins."""
    original_get_object = JournalEntryDetailView.get_object

    def read_then_other_tab_saves(view):
        stale = original_get_object(view)
        JournalEntry.objects.filter(pk=stale.pk).update(
            what_i_learned="Other tab text", version=F("version") + 1
        )
        return stale

    monkeypatch.setattr(JournalEntryDetailView, "get_object", read_then_other_tab_saves)

    response = save(tab(author), entry, "My text", 1)

    assert response.status_code == 409
    assert response.data["server_data"]["what_i_learned"] == "Other tab text"
    entry.refresh_from_db()
    assert (entry.what_i_learned, entry.version) == ("Other tab text", 2)


@pytest.mark.django_db
def test_entry_deleted_in_another_tab_during_the_save_is_404(
    author, entry, monkeypatch
):
    original_get_object = JournalEntryDetailView.get_object

    def read_then_other_tab_deletes(view):
        stale = original_get_object(view)
        JournalEntry.objects.filter(pk=stale.pk).delete()
        return stale

    monkeypatch.setattr(
        JournalEntryDetailView, "get_object", read_then_other_tab_deletes
    )

    assert save(tab(author), entry, "My text", 1).status_code == 404


@pytest.mark.django_db
@pytest.mark.parametrize("method", ["patch", "put"])
def test_update_without_a_version_is_428(author, entry, method):
    body = {"date": "2026-12-01", "what_i_learned": "Blind overwrite"}

    response = getattr(tab(author), method)(url(entry), body, format="json")

    assert response.status_code == 428
    assert response.data["error"] == "precondition_required"
    entry.refresh_from_db()
    assert (entry.what_i_learned, entry.version) == ("First draft", 1)


@pytest.mark.django_db
def test_if_match_header_is_accepted_strong_or_weak(author, entry):
    client = tab(author)

    strong = save(client, entry, "Via strong tag", HTTP_IF_MATCH='"1"')
    weak = save(client, entry, "Via weak tag", HTTP_IF_MATCH='W/"2"')
    stale = save(client, entry, "Stale tag", HTTP_IF_MATCH='"1"')

    assert strong.status_code == 200
    assert strong["ETag"] == '"2"'
    assert weak.status_code == 200
    assert weak["ETag"] == '"3"'
    assert stale.status_code == 409
    assert stale.data["server_version"] == 3


@pytest.mark.django_db
@pytest.mark.parametrize(
    "version, headers",
    [("abc", {}), (0, {}), (-1, {}), (True, {}), (None, {"HTTP_IF_MATCH": "*"})],
)
def test_malformed_precondition_is_400(author, entry, version, headers):
    response = save(tab(author), entry, "Nope", version, **headers)

    assert response.status_code == 400
    assert response.data["error"] == "invalid_precondition"
    entry.refresh_from_db()
    assert entry.version == 1


@pytest.mark.django_db
def test_client_cannot_set_the_version_and_a_rejected_edit_does_not_bump_it(
    author, entry
):
    client = tab(author)

    saved = save(client, entry, "Edited", 1)
    invalid = client.patch(url(entry), {"mood": 9, "version": 2}, format="json")

    # Before #3734 a body "version" was written back over the bumped value.
    assert saved.data["version"] == 2
    assert invalid.status_code == 400
    entry.refresh_from_db()
    assert entry.version == 2


@pytest.mark.django_db
def test_another_users_entry_stays_hidden(entry):
    stranger = User.objects.create_user(username="journal-stranger", password="pw-1")

    response = save(tab(stranger), entry, "Not mine", 1)

    assert response.status_code == 404
    entry.refresh_from_db()
    assert entry.version == 1
