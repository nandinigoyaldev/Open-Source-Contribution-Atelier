"""Unit tests for the Study Groups .ics calendar serializer."""

from datetime import datetime, timedelta, timezone

from django.test import SimpleTestCase

from apps.study_groups.ics import (
    escape_ics_text,
    format_ics_utc,
    serialize_sessions_to_ics,
)


class StudyGroupIcsSerializerTests(SimpleTestCase):
    def test_escapes_special_characters_and_newlines(self):
        raw = "Sync: A, B; C\\D\nLine 2"
        escaped = escape_ics_text(raw)
        self.assertEqual(escaped, "Sync: A\\, B\\; C\\\\D\\nLine 2")

    def test_converts_aware_datetime_to_utc(self):
        ist = timezone(timedelta(hours=5, minutes=30))
        dt = datetime(2026, 12, 28, 19, 30, 0, tzinfo=ist)
        self.assertEqual(format_ics_utc(dt), "20261228T140000Z")

    def test_serializes_stable_uid_and_utc_times(self):
        start = datetime(2026, 12, 28, 15, 0, 0, tzinfo=timezone.utc)
        ics = serialize_sessions_to_ics(
            [
                {
                    "id": 42,
                    "title": "Django, DRF; Deep Dive",
                    "description": "Bring questions\nSee you there",
                    "start_at": start,
                }
            ]
        )
        self.assertIn("BEGIN:VCALENDAR", ics)
        self.assertIn("UID:study-session-42@atelier.local", ics)
        self.assertIn("DTSTART:20261228T150000Z", ics)
        self.assertIn("DTEND:20261228T160000Z", ics)
        self.assertIn("SUMMARY:Django\\, DRF\\; Deep Dive", ics)
        self.assertIn("DESCRIPTION:Bring questions\\nSee you there", ics)
        self.assertIn("END:VCALENDAR", ics)
