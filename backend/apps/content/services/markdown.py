"""Markdown and HTML sanitization for user-submitted lesson comments."""

from __future__ import annotations

import html
import re
import secrets
from urllib.parse import unquote

import nh3

ALLOWED_HTML_TAGS = frozenset({"b", "i", "code", "pre", "blockquote", "a"})
ALLOWED_HTML_ATTRIBUTES: dict[str, set[str]] = {"a": {"href"}}
ALLOWED_URL_SCHEMES = frozenset({"http", "https", "mailto"})
CLEAN_CONTENT_TAGS = frozenset({"script", "style", "iframe", "object", "embed"})

_CONTROL_AND_SPACE_RE = re.compile(r"[\x00-\x20\x7f]+")
_UNSAFE_URL_CHARS_RE = re.compile(r'[\x00-\x1f\x7f<>"\']')
_SCHEME_RE = re.compile(r"^([^/?#]+):")
_FENCE_OPEN_RE = re.compile(r"^([ \t]{0,3})(`{3,}|~{3,})(.*)$")
_REF_DEF_RE = re.compile(
    r"^([ \t]{0,3}\[[^\]\n]+\]:[ \t]*)(<[^>\n]+>|[^\s]+)(.*)$",
    re.MULTILINE,
)
_BLOCKQUOTE_ESCAPED_RE = re.compile(r"^([ \t]{0,3}(?:&gt;[ \t]?)+)", re.MULTILINE)


def is_safe_url(url: str) -> bool:
    """Return True if *url* uses an allowed scheme or is a safe relative reference."""
    if not url or not isinstance(url, str):
        return False

    decoded = url
    for _ in range(3):
        next_decoded = html.unescape(decoded)
        if next_decoded == decoded:
            break
        decoded = next_decoded

    trimmed = decoded.strip()
    if not trimmed:
        return False

    # Reject raw HTML delimiters, quotes, or control characters inside URLs.
    if _UNSAFE_URL_CHARS_RE.search(trimmed):
        return False

    # Collapse ASCII whitespace/control characters when checking schemes because
    # browsers ignore tabs/newlines inside schemes like "java\tscript:".
    compact = _CONTROL_AND_SPACE_RE.sub("", trimmed)
    unquoted = _CONTROL_AND_SPACE_RE.sub("", unquote(compact))

    for candidate in (compact, unquoted):
        if candidate.startswith("//"):
            return False
        match = _SCHEME_RE.match(candidate)
        if match:
            scheme = match.group(1).lower()
            if scheme not in ALLOWED_URL_SCHEMES:
                return False

    return True


def _mask_fenced_code_blocks(text: str, nonce: str) -> tuple[str, list[str]]:
    """Replace fenced code blocks (``` or ~~~) with opaque placeholders."""
    lines = text.split("\n")
    out_lines: list[str] = []
    blocks: list[str] = []
    i = 0

    while i < len(lines):
        match = _FENCE_OPEN_RE.match(lines[i])
        if not match:
            out_lines.append(lines[i])
            i += 1
            continue

        fence = match.group(2)
        fence_char = fence[0]
        fence_len = len(fence)
        info = match.group(3)
        # Backtick info strings cannot contain backticks in CommonMark.
        if fence_char == "`" and "`" in info:
            out_lines.append(lines[i])
            i += 1
            continue

        close_re = re.compile(
            rf"^[ \t]{{0,3}}{re.escape(fence_char)}{{{fence_len},}}[ \t]*$"
        )
        block_lines = [lines[i]]
        i += 1
        while i < len(lines):
            block_lines.append(lines[i])
            if close_re.match(lines[i]):
                i += 1
                break
            i += 1

        placeholder = f"MDPROTECTEDFENCE{nonce}IDX{len(blocks)}END"
        blocks.append("\n".join(block_lines))
        out_lines.append(placeholder)

    return "\n".join(out_lines), blocks


def _mask_inline_code_spans(text: str, nonce: str) -> tuple[str, list[str]]:
    """Replace inline backtick code spans with opaque placeholders."""
    spans: list[str] = []
    out: list[str] = []
    i = 0
    length = len(text)

    while i < length:
        if text[i] != "`":
            out.append(text[i])
            i += 1
            continue

        # Count opening backticks.
        run_end = i
        while run_end < length and text[run_end] == "`":
            run_end += 1
        tick_len = run_end - i

        # Search for matching closing backtick run of identical length.
        search_pos = run_end
        closing_start = -1
        while search_pos < length:
            if text[search_pos] == "\n" and (
                search_pos + 1 < length and text[search_pos + 1] == "\n"
            ):
                break
            if text[search_pos] == "`":
                close_end = search_pos
                while close_end < length and text[close_end] == "`":
                    close_end += 1
                if close_end - search_pos == tick_len:
                    closing_start = search_pos
                    break
                search_pos = close_end
            else:
                search_pos += 1

        if closing_start == -1:
            out.append(text[i:run_end])
            i = run_end
            continue

        span_end = closing_start + tick_len
        placeholder = f"MDPROTECTEDCODE{nonce}IDX{len(spans)}END"
        spans.append(text[i:span_end])
        out.append(placeholder)
        i = span_end

    return "".join(out), spans


def _find_matching_bracket(text: str, open_idx: int) -> int:
    """Find the matching ']' for '[' at *open_idx*, skipping escapes."""
    depth = 0
    i = open_idx
    length = len(text)

    while i < length:
        ch = text[i]
        if ch == "\\" and i + 1 < length:
            i += 2
            continue
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _find_matching_paren(text: str, open_idx: int) -> int:
    """Find the matching ')' for '(' at *open_idx*, tracking balanced parens."""
    depth = 0
    i = open_idx
    length = len(text)

    while i < length:
        ch = text[i]
        if ch == "\\" and i + 1 < length:
            i += 2
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _split_link_destination(raw_dest: str) -> tuple[str, str]:
    """Split a Markdown link target into (url, optional_title_suffix)."""
    stripped = raw_dest.strip()
    if not stripped:
        return "", ""

    if stripped.startswith("<"):
        end_angle = stripped.find(">")
        if end_angle != -1:
            return stripped[1:end_angle], stripped[end_angle + 1 :].strip()

    # Split on first unquoted whitespace outside balanced parentheses.
    paren_depth = 0
    for idx, ch in enumerate(stripped):
        if ch == "(":
            paren_depth += 1
        elif ch == ")" and paren_depth > 0:
            paren_depth -= 1
        elif ch.isspace() and paren_depth == 0:
            return stripped[:idx], stripped[idx:].strip()

    return stripped, ""


def _sanitize_markdown_links(text: str) -> str:
    """Neutralize unsafe URLs in Markdown links and images, including nested ones."""
    out: list[str] = []
    i = 0
    length = len(text)

    while i < length:
        if text[i] == "\\" and i + 1 < length:
            out.append(text[i : i + 2])
            i += 2
            continue

        is_image = text[i] == "!" and i + 1 < length and text[i + 1] == "["
        bracket_start = i + 1 if is_image else i

        if text[bracket_start] != "[":
            out.append(text[i])
            i += 1
            continue

        bracket_end = _find_matching_bracket(text, bracket_start)
        if bracket_end == -1:
            out.append(text[i])
            i += 1
            continue

        # Support inline links/images `[label](dest)` (no space between `]` and `(`).
        if bracket_end + 1 < length and text[bracket_end + 1] == "(":
            paren_end = _find_matching_paren(text, bracket_end + 1)
            if paren_end != -1:
                inner_label = _sanitize_markdown_links(
                    text[bracket_start + 1 : bracket_end]
                )
                raw_dest = text[bracket_end + 2 : paren_end]
                url, title_suffix = _split_link_destination(raw_dest)

                if is_safe_url(url):
                    clean_dest = url.strip()
                    if title_suffix:
                        clean_dest = f"{clean_dest} {title_suffix}"
                    prefix = "!" if is_image else ""
                    out.append(f"{prefix}[{inner_label}]({clean_dest})")
                else:
                    if is_image:
                        out.append(inner_label)
                    else:
                        out.append(f"[{inner_label}](#)")

                i = paren_end + 1
                continue

        # Not a complete `[...](...)`; advance by one char so nested links inside
        # unclosed or non-link brackets are still scanned.
        out.append(text[i])
        i += 1

    return "".join(out)


def _sanitize_reference_definitions(text: str) -> str:
    """Neutralize unsafe URLs in Markdown reference link definitions."""

    def _replace(match: re.Match[str]) -> str:
        prefix, raw_target, suffix = match.groups()
        url = (
            raw_target[1:-1]
            if raw_target.startswith("<") and raw_target.endswith(">")
            else raw_target
        )
        if is_safe_url(url):
            return match.group(0)
        return f"{prefix}#{suffix}"

    return _REF_DEF_RE.sub(_replace, text)


def _clean_html(text: str) -> str:
    """Sanitize raw HTML with nh3 while preserving Markdown blockquote markers."""
    cleaned = nh3.clean(
        text,
        tags=ALLOWED_HTML_TAGS,
        clean_content_tags=CLEAN_CONTENT_TAGS,
        attributes=ALLOWED_HTML_ATTRIBUTES,
        url_schemes=ALLOWED_URL_SCHEMES,
        link_rel="noopener noreferrer",
        strip_comments=True,
    )
    # nh3 escapes leading '>' characters as '&gt;'; restore them at line starts
    # after nh3 has normalized all HTML tags so Markdown blockquotes survive.
    return _BLOCKQUOTE_ESCAPED_RE.sub(
        lambda m: m.group(1).replace("&gt;", ">"),
        cleaned,
    )


def sanitize_comment_markdown(markdown_text: str) -> str:
    """Sanitize user-submitted Markdown before persisting it to the database.

    Protects against stored XSS via raw HTML (such as ``<iframe>`` or
    ``<script>``), ``javascript:`` / ``data:`` URIs, and nested Markdown link
    bypasses while leaving fenced code blocks, inline code, and safe Markdown
    formatting intact.
    """
    if not markdown_text:
        return ""

    # Strip NUL bytes early to prevent parser smuggling; pick a collision-free nonce.
    text = markdown_text.replace("\x00", "")
    nonce = secrets.token_hex(8)
    while nonce in text:
        nonce = secrets.token_hex(8)

    text, fenced_blocks = _mask_fenced_code_blocks(text, nonce)
    text, inline_spans = _mask_inline_code_spans(text, nonce)

    text = _sanitize_markdown_links(text)
    text = _sanitize_reference_definitions(text)
    text = _clean_html(text)

    for idx, span in enumerate(inline_spans):
        text = text.replace(f"MDPROTECTEDCODE{nonce}IDX{idx}END", span)
    for idx, block in enumerate(fenced_blocks):
        text = text.replace(f"MDPROTECTEDFENCE{nonce}IDX{idx}END", block)

    return text
