"""
Persisted queries for the GraphQL gateway.

Clients send the id of a document that was registered ahead of time instead of
the document itself. The id is the SHA-256 hex digest of the document text, as
in Apollo's persisted query convention, so the same id works for every client.

Only documents in the allowlist are executed. Raw queries are refused unless
``GRAPHQL_ALLOW_RAW_QUERIES`` is on, which defaults to ``DEBUG``. Production
therefore stays locked down without any extra configuration.

The allowlist is a JSON object of ``{id: document}`` read from
``GRAPHQL_PERSISTED_QUERIES_FILE``. Build it with
``python manage.py graphql_persisted_queries <dir>``.
"""

import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

from django.conf import settings

logger = logging.getLogger(__name__)

DEFAULT_MANIFEST = Path(__file__).resolve().parent / "persisted_queries.json"
_ID_RE = re.compile(r"^[0-9a-f]{64}$")


class PersistedQueryError(Exception):
    """A request did not name an allowlisted document."""

    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status

    def as_response(self) -> Dict[str, Any]:
        return {
            "errors": [{"message": self.message, "extensions": {"code": self.code}}]
        }


def hash_query(query: str) -> str:
    return hashlib.sha256(query.encode("utf-8")).hexdigest()


def raw_queries_allowed() -> bool:
    """True only when the dev flag is on. Defaults to ``settings.DEBUG``."""
    return bool(getattr(settings, "GRAPHQL_ALLOW_RAW_QUERIES", settings.DEBUG))


def load_allowlist() -> Dict[str, str]:
    """Read the manifest. A missing or broken file means an empty allowlist."""
    path = Path(getattr(settings, "GRAPHQL_PERSISTED_QUERIES_FILE", DEFAULT_MANIFEST))
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        logger.error("GraphQL persisted query manifest could not be read: %s", path)
        return {}
    if not isinstance(data, dict):
        logger.error("GraphQL persisted query manifest must be a JSON object")
        return {}
    allowlist = {}
    for query_id, document in data.items():
        if isinstance(document, str) and hash_query(document) == query_id:
            allowlist[query_id] = document
        else:
            # An entry whose id is not the hash of its text was edited by hand.
            logger.warning("Ignoring persisted query with mismatched id")
    return allowlist


def extract_query_id(body: Mapping[str, Any]) -> Optional[str]:
    """Pull the id from ``id``/``queryId`` or ``extensions.persistedQuery``."""
    for key in ("id", "queryId"):
        value = body.get(key)
        if value:
            return value if isinstance(value, str) else ""
    extensions = body.get("extensions")
    if isinstance(extensions, Mapping):
        persisted = extensions.get("persistedQuery")
        if isinstance(persisted, Mapping) and persisted.get("sha256Hash"):
            value = persisted["sha256Hash"]
            return value if isinstance(value, str) else ""
    return None


def resolve_query(
    query_id: Optional[str],
    query: Optional[str],
    allowlist: Optional[Mapping[str, str]] = None,
) -> str:
    """Return the document to execute or raise ``PersistedQueryError``.

    A persisted id always wins over a raw query sent with it, so a client cannot
    smuggle a different document in next to an allowlisted id.
    """
    if query_id is not None:
        if allowlist is None:
            allowlist = load_allowlist()
        document = allowlist.get(query_id) if _ID_RE.match(query_id) else None
        if document is None:
            # Log the id, never a document, and only a bounded slice of it.
            logger.warning("Unknown GraphQL persisted query id: %.64r", query_id)
            raise PersistedQueryError(
                "PERSISTED_QUERY_NOT_FOUND", "Unknown persisted query id"
            )
        return document
    if query and isinstance(query, str):
        if raw_queries_allowed():
            return query
        raise PersistedQueryError(
            "PERSISTED_QUERY_REQUIRED",
            "Raw queries are not accepted, send a persisted query id",
        )
    raise PersistedQueryError("BAD_REQUEST", "Query is required")


def build_manifest(documents: Mapping[str, str]) -> Dict[str, str]:
    """Map each document to its id, keyed by id and sorted for stable diffs."""
    return {hash_query(doc): doc for doc in sorted(documents.values())}
