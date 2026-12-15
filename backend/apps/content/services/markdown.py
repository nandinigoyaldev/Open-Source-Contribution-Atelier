"""Markdown and HTML sanitization for user-submitted lesson comments."""

from __future__ import annotations

import html
import re
import secrets
from dataclasses import dataclass, field
from html.parser import HTMLParser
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
_AUTOLINK_RE = re.compile(
    r'(?<![="\'])<((?:https?://|mailto:)[^<>\s]+)>', re.IGNORECASE
)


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

        run_end = i
        while run_end < length and text[run_end] == "`":
            run_end += 1
        tick_len = run_end - i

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


def _compute_delimiter_pairs(text: str) -> tuple[dict[int, int], dict[int, int]]:
    """Precompute matching '['/']' and '('/')' indices in a single linear pass."""
    bracket_pairs: dict[int, int] = {}
    paren_pairs: dict[int, int] = {}
    bracket_stack: list[int] = []
    paren_stack: list[int] = []

    i = 0
    length = len(text)
    while i < length:
        ch = text[i]
        if ch == "\\" and i + 1 < length:
            i += 2
            continue
        if ch == "[":
            bracket_stack.append(i)
        elif ch == "]" and bracket_stack:
            bracket_pairs[bracket_stack.pop()] = i
        elif ch == "(":
            paren_stack.append(i)
        elif ch == ")" and paren_stack:
            paren_pairs[paren_stack.pop()] = i
        i += 1

    return bracket_pairs, paren_pairs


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


@dataclass
class _LinkFrame:
    end_idx: int
    resume_idx: int
    is_image: bool
    raw_dest: str
    buf: list[str] = field(default_factory=list)


def _format_sanitized_link(inner_label: str, raw_dest: str, *, is_image: bool) -> str:
    url, title_suffix = _split_link_destination(raw_dest)
    if is_safe_url(url):
        clean_dest = url.strip()
        if title_suffix:
            clean_dest = f"{clean_dest} {title_suffix}"
        prefix = "!" if is_image else ""
        return f"{prefix}[{inner_label}]({clean_dest})"
    if is_image:
        return inner_label
    return f"[{inner_label}](#)"


def _sanitize_markdown_links(text: str) -> str:
    """Neutralize unsafe URLs in Markdown links and images iteratively in O(N)."""
    bracket_pairs, paren_pairs = _compute_delimiter_pairs(text)
    length = len(text)
    stack: list[_LinkFrame] = [
        _LinkFrame(end_idx=length, resume_idx=length, is_image=False, raw_dest="")
    ]
    i = 0

    while i < length or len(stack) > 1:
        top = stack[-1]
        if i == top.end_idx and len(stack) > 1:
            finished = stack.pop()
            rendered = _format_sanitized_link(
                "".join(finished.buf),
                finished.raw_dest,
                is_image=finished.is_image,
            )
            stack[-1].buf.append(rendered)
            i = finished.resume_idx
            continue

        if text[i] == "\\" and i + 1 < top.end_idx:
            top.buf.append(text[i : i + 2])
            i += 2
            continue

        is_image = text[i] == "!" and i + 1 < top.end_idx and text[i + 1] == "["
        bracket_start = i + 1 if is_image else i

        if text[bracket_start] == "[":
            bracket_end = bracket_pairs.get(bracket_start)
            if (
                bracket_end is not None
                and bracket_end < top.end_idx
                and bracket_end + 1 < top.end_idx
                and text[bracket_end + 1] == "("
            ):
                paren_end = paren_pairs.get(bracket_end + 1)
                if paren_end is not None and paren_end < top.end_idx:
                    stack.append(
                        _LinkFrame(
                            end_idx=bracket_end,
                            resume_idx=paren_end + 1,
                            is_image=is_image,
                            raw_dest=text[bracket_end + 2 : paren_end],
                        )
                    )
                    i = bracket_start + 1
                    continue

        top.buf.append(text[i])
        i += 1

    return "".join(stack[0].buf)


def _sanitize_reference_definitions_and_mask(
    text: str, nonce: str
) -> tuple[str, list[str]]:
    """Sanitize reference definitions and mask safe angle-bracket URLs before nh3."""
    masked_urls: list[str] = []

    def _mask_url(raw_angle_url: str) -> str:
        placeholder = f"MDPROTECTEDURL{nonce}IDX{len(masked_urls)}END"
        masked_urls.append(raw_angle_url)
        return placeholder

    def _replace_ref(match: re.Match[str]) -> str:
        prefix, raw_target, suffix = match.groups()
        is_angle = raw_target.startswith("<") and raw_target.endswith(">")
        url = raw_target[1:-1] if is_angle else raw_target
        if not is_safe_url(url):
            return f"{prefix}#{suffix}"
        if is_angle:
            return f"{prefix}{_mask_url(raw_target)}{suffix}"
        return match.group(0)

    text = _REF_DEF_RE.sub(_replace_ref, text)

    def _replace_autolink(match: re.Match[str]) -> str:
        url = match.group(1)
        if not is_safe_url(url):
            return match.group(0)
        return _mask_url(match.group(0))

    text = _AUTOLINK_RE.sub(_replace_autolink, text)
    return text, masked_urls


class _Nh3TokenCollector(HTMLParser):
    """Collect sanitized HTML tags and text/entity tokens without unescaping tags."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.tokens: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tokens.append(("tag", self.get_starttag_text() or f"<{tag}>"))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tokens.append(("tag", self.get_starttag_text() or f"<{tag} />"))

    def handle_endtag(self, tag: str) -> None:
        self.tokens.append(("tag", f"</{tag}>"))

    def handle_data(self, data: str) -> None:
        self.tokens.append(("text", data))

    def handle_entityref(self, name: str) -> None:
        self.tokens.append(("entity", f"&{name};"))

    def handle_charref(self, name: str) -> None:
        self.tokens.append(("entity", f"&#{name};"))


def _restore_plain_text_chars(cleaned_html: str) -> str:
    """Restore ordinary '&', '<', '>' in nh3 text nodes without creating HTML tags."""
    collector = _Nh3TokenCollector()
    collector.feed(cleaned_html)
    collector.close()

    tokens = collector.tokens
    out: list[str] = []
    in_escaped_tag = False

    for idx, (kind, value) in enumerate(tokens):
        if kind == "tag":
            in_escaped_tag = False
            out.append(value)
            continue

        if kind == "text":
            if ">" in value or "\n" in value:
                in_escaped_tag = False
            out.append(value)
            continue

        # Entity token inside text node.
        if value == "&amp;":
            out.append("&")
        elif value == "&lt;":
            next_char = ""
            if idx + 1 < len(tokens):
                next_kind, next_val = tokens[idx + 1]
                if next_kind in ("text", "entity") and next_val:
                    next_char = next_val[0]
            if next_char and (
                next_char.isascii() and next_char.isalpha() or next_char in "/!?"
            ):
                in_escaped_tag = True
                out.append("&lt;")
            else:
                out.append("<")
        elif value == "&gt;":
            if in_escaped_tag:
                in_escaped_tag = False
                out.append("&gt;")
            else:
                out.append(">")
        else:
            out.append(value)

    return "".join(out)


def _clean_html(text: str) -> str:
    """Sanitize raw HTML with nh3 while preserving ordinary Markdown text characters."""
    cleaned = nh3.clean(
        text,
        tags=ALLOWED_HTML_TAGS,
        clean_content_tags=CLEAN_CONTENT_TAGS,
        attributes=ALLOWED_HTML_ATTRIBUTES,
        url_schemes=ALLOWED_URL_SCHEMES,
        link_rel="noopener noreferrer",
        strip_comments=True,
    )
    return _restore_plain_text_chars(cleaned)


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
    text, masked_urls = _sanitize_reference_definitions_and_mask(text, nonce)
    text = _clean_html(text)

    for idx, url in enumerate(masked_urls):
        text = text.replace(f"MDPROTECTEDURL{nonce}IDX{idx}END", url)
    for idx, span in enumerate(inline_spans):
        text = text.replace(f"MDPROTECTEDCODE{nonce}IDX{idx}END", span)
    for idx, block in enumerate(fenced_blocks):
        text = text.replace(f"MDPROTECTEDFENCE{nonce}IDX{idx}END", block)

    return text
