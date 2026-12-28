import pytest

from .note_queue import NoteModerationQueue


def test_flagged_note_is_pending_and_hidden_until_approved():
    queue = NoteModerationQueue()
    clean = queue.submit_note("n1", "u1", "Great tutorial on git rebase!")
    flagged = queue.submit_note("n2", "u2", "Click here for FREE MONEY spam")

    assert clean.status == "published"
    assert clean.is_publicly_visible is True
    assert flagged.status == "pending"
    assert flagged.flag_reason == "spam"
    assert flagged.is_publicly_visible is False


def test_moderator_approve_and_reject_notify_author():
    queue = NoteModerationQueue()
    notifications = []

    def fake_notify(author_id, subject, body):
        notifications.append((author_id, subject, body))

    queue.submit_note("n1", "author-1", "Possible scam link")
    approved = queue.decide("n1", "approve", "mod-1", "False positive", fake_notify)
    assert approved.status == "approved"
    assert approved.is_publicly_visible is True

    queue.submit_note("n2", "author-2", "Contains hate speech")
    rejected = queue.decide("n2", "reject", "mod-1", "Violates guidelines", fake_notify)
    assert rejected.status == "rejected"
    assert rejected.is_publicly_visible is False

    assert len(notifications) == 2
    assert notifications[0][0] == "author-1"
    assert "False positive" in notifications[0][2]
    assert notifications[1][0] == "author-2"
    assert "Violates guidelines" in notifications[1][2]


def test_queue_is_paginated_and_filterable_by_reason():
    queue = NoteModerationQueue()
    for i in range(5):
        queue.submit_note(f"spam-{i}", f"u-{i}", "buy now spam offer")
    queue.submit_note("abuse-1", "u-9", "hate message")

    page1 = queue.list_queue(reason="spam", page=1, page_size=2)
    assert page1["total"] == 5
    assert len(page1["items"]) == 2
    assert page1["has_next"] is True

    page3 = queue.list_queue(reason="spam", page=3, page_size=2)
    assert len(page3["items"]) == 1
    assert page3["has_next"] is False

    abuse_only = queue.list_queue(reason="abuse", page=1, page_size=10)
    assert abuse_only["total"] == 1
    assert abuse_only["items"][0].note_id == "abuse-1"


def test_invalid_action_raises_value_error():
    queue = NoteModerationQueue()
    queue.submit_note("n1", "u1", "spam note")
    with pytest.raises(ValueError):
        queue.decide("n1", "ignore", "mod-1", "nope", lambda *_: None)
