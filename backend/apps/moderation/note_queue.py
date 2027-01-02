from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Dict, Optional

FLAG_KEYWORDS: Dict[str, str] = {
    "spam": "spam",
    "buy now": "spam",
    "free money": "spam",
    "hate": "abuse",
    "abuse": "abuse",
    "scam": "fraud",
}


def detect_flag_reason(content: str) -> Optional[str]:
    """Simple heuristic check returning a moderation reason if content is flagged."""
    lowered = content.lower()
    for keyword, reason in FLAG_KEYWORDS.items():
        if keyword in lowered:
            return reason
    return None


@dataclass
class ModeratedNote:
    note_id: str
    author_id: str
    content: str
    status: str  # "published" | "pending" | "approved" | "rejected"
    flag_reason: Optional[str] = None
    decision_reason: Optional[str] = None
    decided_by: Optional[str] = None
    created_at: str = ""
    decided_at: Optional[str] = None

    @property
    def is_publicly_visible(self) -> bool:
        return self.status in {"published", "approved"}


@dataclass
class NoteModerationQueue:
    """Manages pending notes, moderator decisions, filtering, pagination, and author notifications."""

    _notes: Dict[str, ModeratedNote] = field(default_factory=dict)

    def submit_note(
        self,
        note_id: str,
        author_id: str,
        content: str,
        now: Optional[datetime] = None,
    ) -> ModeratedNote:
        reason = detect_flag_reason(content)
        ts = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
        status = "pending" if reason else "published"
        note = ModeratedNote(
            note_id=note_id,
            author_id=author_id,
            content=content,
            status=status,
            flag_reason=reason,
            created_at=ts,
        )
        self._notes[note_id] = note
        return note

    def list_queue(
        self,
        *,
        reason: Optional[str] = None,
        page: int = 1,
        page_size: int = 10,
    ) -> dict:
        """Return a paginated, optionally reason-filtered list of pending notes."""
        if page < 1 or page_size < 1:
            raise ValueError("page and page_size must be positive integers")
        pending = [
            n
            for n in self._notes.values()
            if n.status == "pending" and (reason is None or n.flag_reason == reason)
        ]
        total = len(pending)
        start = (page - 1) * page_size
        end = start + page_size
        return {
            "items": pending[start:end],
            "total": total,
            "page": page,
            "page_size": page_size,
            "has_next": end < total,
        }

    def decide(
        self,
        note_id: str,
        action: str,
        moderator_id: str,
        reason: str,
        notify_author: Callable[[str, str, str], None],
        now: Optional[datetime] = None,
    ) -> ModeratedNote:
        """Approve or reject a pending note with a reason and notify the author."""
        if action not in {"approve", "reject"}:
            raise ValueError(f"Unsupported moderation action: {action}")
        note = self._notes.get(note_id)
        if note is None:
            raise KeyError(f"Note not found: {note_id}")
        if note.status != "pending":
            raise ValueError(f"Note {note_id} is not pending moderation")

        note.status = "approved" if action == "approve" else "rejected"
        note.decision_reason = reason
        note.decided_by = moderator_id
        note.decided_at = (
            (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat()
        )

        notify_author(
            note.author_id,
            f"Note {note.status}",
            f"Your note ({note.note_id}) was {note.status}. Reason: {reason}",
        )
        return note
