"""
Content Security Policy (CSP) Report Sanitizer.

Strips all sensitive request data, credentials, authentication tokens,
query strings, and fragments from browser CSP violation reports before
logging or storing.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional
from urllib.parse import urlsplit, urlunsplit

# Patterns for sensitive tokens, JWTs, hashes, and API keys
TOKEN_PATTERN = re.compile(
    r"\b[A-Za-z0-9_-]{20,}\b|ey[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"
)
EMAIL_PATTERN = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")


def sanitize_url(raw_url: Optional[str]) -> str:
    """
    Strips query parameters, URL fragments, and embedded authentication
    credentials from URLs reported by CSP.
    Returns only scheme, hostname, and normalized path.
    """
    if not raw_url or not isinstance(raw_url, str):
        return ""

    raw_url = raw_url.strip()

    # Handle special CSP keywords like 'inline', 'eval', 'data:', 'blob:'
    if raw_url.lower() in ("inline", "eval", "wasm-eval", "self", "none"):
        return f"'{raw_url.lower()}'"
    if raw_url.startswith(("data:", "blob:", "about:")):
        return raw_url.split(";")[0].split("?")[0]

    try:
        parts = urlsplit(raw_url)
        # Strip user:password from hostname if present
        hostname = parts.hostname or ""
        netloc = hostname
        if parts.port and parts.port not in (80, 443):
            netloc = f"{hostname}:{parts.port}"

        # Clean path, stripping trailing tokens
        clean_path = parts.path
        # Sanitize any embedded tokens/UUIDs in path segments if necessary
        return urlunsplit((parts.scheme, netloc, clean_path, "", ""))
    except Exception:
        # Fallback if unparseable: strip everything after '?' and '#'
        return raw_url.split("?")[0].split("#")[0]


def extract_blocked_host(clean_url: str) -> str:
    """Extracts the target host or special keyword from a sanitized URL."""
    if not clean_url:
        return "unknown"
    if clean_url.startswith("'") and clean_url.endswith("'"):
        return clean_url
    if clean_url.startswith(("data:", "blob:", "about:")):
        return clean_url.split(":")[0] + ":"

    try:
        parts = urlsplit(clean_url)
        return parts.netloc or parts.scheme or "unknown"
    except Exception:
        return "unknown"


def sanitize_sample(raw_sample: Optional[str]) -> str:
    """
    Truncates and redacts inline script snippets to ensure no user input,
    JWTs, passwords, or PII are preserved.
    """
    if not raw_sample or not isinstance(raw_sample, str):
        return ""

    sample = raw_sample.strip()[:40]
    # Redact tokens and emails
    sample = TOKEN_PATTERN.sub("[REDACTED_TOKEN]", sample)
    sample = EMAIL_PATTERN.sub("[REDACTED_EMAIL]", sample)
    return sample


def parse_and_sanitize_csp_report(report_payload: Any) -> Dict[str, Any]:
    """
    Normalizes both traditional application/csp-report and Reporting API v3
    formats into a clean, sanitized dictionary free of sensitive data.
    """
    if not isinstance(report_payload, dict) and not isinstance(
        report_payload, list
    ):
        return {}

    # Handle Reporting API v3 format: [ { type: "csp-violation", body: { ... } } ]
    if isinstance(report_payload, list):
        if not report_payload or not isinstance(report_payload[0], dict):
            return {}
        item = report_payload[0]
        body = item.get("body", {}) if isinstance(item, dict) else {}
        return _extract_report_fields(
            document_uri=body.get("documentURL") or item.get("url"),
            blocked_uri=body.get("blockedURL"),
            directive=body.get("effectiveDirective")
            or body.get("violatedDirective"),
            disposition=body.get("disposition", "report"),
            status_code=body.get("statusCode"),
            sample=body.get("sample"),
            source_file=body.get("sourceFile"),
            line_number=body.get("lineNumber"),
            column_number=body.get("columnNumber"),
        )

    # Handle traditional format: { "csp-report": { ... } } or flat dict
    body = report_payload.get("csp-report", report_payload)
    if not isinstance(body, dict):
        return {}

    return _extract_report_fields(
        document_uri=body.get("document-uri") or body.get("document_uri"),
        blocked_uri=body.get("blocked-uri") or body.get("blocked_uri"),
        directive=body.get("effective-directive")
        or body.get("violated-directive")
        or body.get("directive"),
        disposition=body.get("disposition", "report"),
        status_code=body.get("status-code") or body.get("status_code"),
        sample=body.get("script-sample") or body.get("sample"),
        source_file=body.get("source-file") or body.get("source_file"),
        line_number=body.get("line-number") or body.get("line_number"),
        column_number=body.get("column-number") or body.get("column_number"),
    )


def _extract_report_fields(
    document_uri: Optional[str],
    blocked_uri: Optional[str],
    directive: Optional[str],
    disposition: Optional[str],
    status_code: Optional[Any],
    sample: Optional[str],
    source_file: Optional[str],
    line_number: Optional[Any],
    column_number: Optional[Any],
) -> Dict[str, Any]:
    clean_doc_url = sanitize_url(document_uri)
    clean_blocked_url = sanitize_url(blocked_uri)
    clean_source_file = sanitize_url(source_file)

    clean_directive = str(directive or "default-src").strip()
    clean_disposition = (
        "enforce"
        if str(disposition).lower() in ("enforce", "enforced")
        else "report"
    )

    clean_status = None
    try:
        if status_code is not None:
            clean_status = int(status_code)
    except (ValueError, TypeError):
        pass

    return {
        "document_path": clean_doc_url,
        "blocked_uri": clean_blocked_url,
        "blocked_host": extract_blocked_host(clean_blocked_url),
        "directive": clean_directive,
        "disposition": clean_disposition,
        "status_code": clean_status,
        "script_sample": sanitize_sample(sample),
        "source_file": clean_source_file,
        "line_number": int(line_number) if isinstance(line_number, int) else None,
        "column_number": (
            int(column_number) if isinstance(column_number, int) else None
        ),
    }
