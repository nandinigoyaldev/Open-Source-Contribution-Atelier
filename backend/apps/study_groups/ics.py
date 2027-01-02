"""RFC 5545 (.ics) calendar serializer for Study Group sessions."""

from __future__ import annotations

from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from typing import Any, Iterable, Mapping


def escape_ics_text(value: str) -> str:
    """Escape special characters in ICS text values per RFC 5545."""
    if not value:
        return ""
    return (
        value.replace("\\", "\\\\")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace("\r", "\\n")
        .replace(";", "\\;")
        .replace(",", "\\,")
    )


def format_ics_utc(dt: datetime) -> str:
    """Format a datetime as UTC YYYYMMDDTHHMMSSZ."""
    if dt.tzinfo is None:
        utc_dt = dt.replace(tzinfo=dt_timezone.utc)
    else:
        utc_dt = dt.astimezone(dt_timezone.utc)
    return utc_dt.strftime("%Y%m%dT%H%M%SZ")


def serialize_sessions_to_ics(sessions: Iterable[Mapping[str, Any]]) -> str:
    """Serialize study group sessions into an RFC 5545 VCALENDAR string."""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Open Source Contribution Atelier//Study Groups//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
    ]

    for session in sessions:
        session_id = session["id"]
        start_dt: datetime = session["start_at"]
        end_dt: datetime = session.get("end_at") or (start_dt + timedelta(hours=1))
        summary = escape_ics_text(str(session.get("title", "Study Session")))
        description = escape_ics_text(str(session.get("description", "")))
        uid = f"study-session-{session_id}@atelier.local"

        lines.extend(
            [
                "BEGIN:VEVENT",
                f"UID:{uid}",
                f"DTSTAMP:{format_ics_utc(start_dt)}",
                f"DTSTART:{format_ics_utc(start_dt)}",
                f"DTEND:{format_ics_utc(end_dt)}",
                f"SUMMARY:{summary}",
                f"DESCRIPTION:{description}",
                "END:VEVENT",
            ]
        )

    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
