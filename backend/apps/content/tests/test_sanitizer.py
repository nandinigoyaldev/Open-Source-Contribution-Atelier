"""Security and preservation tests for comment markdown sanitization (#3565)."""

import time

import pytest
from django.contrib.auth import get_user_model

from apps.content.models import (
    Comment,
    Lesson,
    LessonComment,
    LessonFeedback,
    LessonThread,
)
from apps.content.serializers import (
    LessonFeedbackCreateSerializer,
    LessonFeedbackSerializer,
)
from apps.content.services.markdown import is_safe_url, sanitize_comment_markdown


class TestIsSafeUrl:
    @pytest.mark.parametrize(
        "url",
        [
            "https://example.com",
            "http://example.com/path?a=1&b=2#sec",
            "https://en.wikipedia.org/wiki/Foo_(bar)",
            "mailto:maintainer@example.com",
            "/lessons/intro-to-git",
            "#section-1",
        ],
    )
    def test_allows_safe_urls(self, url):
        assert is_safe_url(url) is True

    @pytest.mark.parametrize(
        "url",
        [
            "",
            "   ",
            "javascript:alert(1)",
            "JaVaScRiPt:alert(1)",
            "java\tscript:alert(1)",
            "java\nscript:alert(1)",
            "&#106;&#97;vascript:alert(1)",
            "java&#x09;script:alert(1)",
            "%6a%61%76%61%73%63%72%69%70%74:alert(1)",
            "vbscript:msgbox(1)",
            "data:text/html,<script>alert(1)</script>",
            "data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==",
            "data:image/png;base64,AAAA",
            "//evil.example.com/phish",
            'https://example.com" onclick="alert(1)',
        ],
    )
    def test_rejects_unsafe_urls(self, url):
        assert is_safe_url(url) is False


class TestSanitizeCommentMarkdownSecurity:
    def test_strips_iframe_and_script_tags(self):
        payload = (
            'Hello <iframe src="https://evil.example/embed">fallback</iframe> '
            '<script>alert("xss")</script>world'
        )
        cleaned = sanitize_comment_markdown(payload)
        assert "<iframe" not in cleaned.lower()
        assert "evil.example" not in cleaned
        assert "<script" not in cleaned.lower()
        assert "alert(" not in cleaned
        assert "Hello" in cleaned
        assert "world" in cleaned

    def test_strips_multiline_iframe_and_event_handlers(self):
        payload = (
            '<iframe src="data:text/html,<script>alert(1)</script>"\n'
            ">bad</iframe>\n"
            '<img src="x" onerror="alert(1)">\n'
            '<svg onload="alert(1)"></svg>\n'
            '<b onclick="alert(1)">bold</b>'
        )
        cleaned = sanitize_comment_markdown(payload)
        assert "<iframe" not in cleaned.lower()
        assert "<img" not in cleaned.lower()
        assert "<svg" not in cleaned.lower()
        assert "onerror" not in cleaned.lower()
        assert "onload" not in cleaned.lower()
        assert "onclick" not in cleaned.lower()
        assert "<b>bold</b>" in cleaned

    def test_enforces_tag_allowlist_and_link_rel(self):
        payload = (
            '<a href="https://example.com" target="_blank" rel="opener" onclick="x()">link</a> '
            "<div>inside</div> <b>b</b> <i>i</i> <code>c</code> <pre>p</pre> <blockquote>q</blockquote>"
        )
        cleaned = sanitize_comment_markdown(payload)
        assert (
            '<a href="https://example.com" rel="noopener noreferrer">link</a>'
            in cleaned
        )
        assert "target=" not in cleaned
        assert "onclick=" not in cleaned
        assert "<div" not in cleaned
        assert "inside" in cleaned
        assert "<b>b</b>" in cleaned
        assert "<i>i</i>" in cleaned
        assert "<code>c</code>" in cleaned
        assert "<pre>p</pre>" in cleaned
        assert "<blockquote>q</blockquote>" in cleaned

    @pytest.mark.parametrize(
        "payload",
        [
            "[click](javascript:alert(1))",
            "[click](JaVaScRiPt:alert(1))",
            "[click](java\tscript:alert(1))",
            "[click](&#106;&#97;vascript:alert(1))",
            "[click](<javascript:alert(1)>)",
            "[click](data:text/html,<script>alert(1)</script>)",
            "[click](data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==)",
            "[click](vbscript:msgbox(1))",
            '<a href="javascript:alert(1)">click</a>',
            '<a href="data:text/html,<script>alert(1)</script>">click</a>',
            '<a href="java&#x09;script:alert(1)">click</a>',
        ],
    )
    def test_blocks_javascript_and_data_uris_in_links(self, payload):
        cleaned = sanitize_comment_markdown(payload)
        assert "javascript:" not in cleaned.lower()
        assert "data:text/html" not in cleaned.lower()
        assert "vbscript:" not in cleaned.lower()

    def test_blocks_nested_markdown_link_bypass_vectors(self):
        nested_inner = "[[click](javascript:alert(1))](https://example.com)"
        cleaned_inner = sanitize_comment_markdown(nested_inner)
        assert "javascript:" not in cleaned_inner.lower()
        assert "https://example.com" in cleaned_inner

        nested_outer = (
            "[[click](https://example.com)](data:text/html,<script>alert(1)</script>)"
        )
        cleaned_outer = sanitize_comment_markdown(nested_outer)
        assert "data:text/html" not in cleaned_outer.lower()
        assert "<script" not in cleaned_outer.lower()

        nested_iframe = (
            '[<iframe src="https://evil.test"></iframe>](https://example.com)'
        )
        cleaned_iframe = sanitize_comment_markdown(nested_iframe)
        assert "<iframe" not in cleaned_iframe.lower()
        assert "evil.test" not in cleaned_iframe

        unclosed_nested = "[ [bad](javascript:alert(1))"
        cleaned_unclosed = sanitize_comment_markdown(unclosed_nested)
        assert "javascript:" not in cleaned_unclosed.lower()

    def test_blocks_markdown_images_with_unsafe_src_and_reference_links(self):
        img_xss = "![pic](data:text/html,<script>alert(1)</script>)"
        cleaned_img = sanitize_comment_markdown(img_xss)
        assert "data:text/html" not in cleaned_img.lower()
        assert "<script" not in cleaned_img.lower()

        ref_xss = "[click][xss]\n\n[xss]: javascript:alert(1)"
        cleaned_ref = sanitize_comment_markdown(ref_xss)
        assert "javascript:" not in cleaned_ref.lower()

    def test_blocks_nul_byte_smuggling(self):
        payload = "[click](java\x00script:alert(1)) \x00FENCE_abc_0\x00"
        cleaned = sanitize_comment_markdown(payload)
        assert "\x00" not in cleaned
        assert "javascript:" not in cleaned.lower()

    def test_handles_many_unmatched_brackets_linearly(self):
        payload = "[" * 20000
        start = time.monotonic()
        cleaned = sanitize_comment_markdown(payload)
        elapsed = time.monotonic() - start
        assert cleaned == payload
        assert elapsed < 1.0

    def test_handles_deeply_nested_links_without_recursion_error(self):
        depth = 1500
        inner = "[bad](javascript:alert(1))"
        payload = ("[" * depth) + inner + ("](https://example.com)" * depth)
        cleaned = sanitize_comment_markdown(payload)
        assert "javascript:" not in cleaned.lower()
        assert "[bad](#)" in cleaned
        assert cleaned.endswith("](https://example.com)" * depth)

    def test_preserves_safe_angle_links_while_rejecting_unsafe_ones(self):
        md = (
            "Ref [x][r] and autolink <https://example.com/a?x=1> "
            "and <mailto:hi@example.com>.\n\n"
            "[r]: <https://example.com/ref>\n"
            "[bad]: <javascript:alert(1)>\n"
            "<data:text/html,<script>alert(1)</script>>"
        )
        cleaned = sanitize_comment_markdown(md)
        assert "[r]: <https://example.com/ref>" in cleaned
        assert "<https://example.com/a?x=1>" in cleaned
        assert "<mailto:hi@example.com>" in cleaned
        assert "javascript:" not in cleaned.lower()
        assert "data:text/html" not in cleaned.lower()

    def test_preserves_ordinary_text_chars_without_unescaping_escaped_tags(self):
        plain = "A & B, 2 < 3, 4 > 2, and [q](https://example.com?a=1&b=2)"
        assert sanitize_comment_markdown(plain) == plain

        escaped_attack = "&lt;script&gt;alert(1)&lt;/script&gt; &amp;lt;iframe&gt;"
        cleaned = sanitize_comment_markdown(escaped_attack)
        assert "<script" not in cleaned.lower()
        assert "<iframe" not in cleaned.lower()
        assert "&lt;script&gt;" in cleaned


class TestSafeMarkdownPreservation:
    def test_preserves_bold_italic_lists_and_blockquotes(self):
        md = (
            "This is **bold** and *italic*.\n\n"
            "- first item\n"
            "- second item\n\n"
            "1. step one\n"
            "2. step two\n\n"
            "> A helpful quote\n"
            ">> Nested quote"
        )
        cleaned = sanitize_comment_markdown(md)
        assert cleaned == md

    def test_preserves_fenced_code_blocks_and_inline_code_untouched(self):
        md = (
            'Inline `<iframe src="https://example.com">` and `` `javascript:alert(1)` ``.\n\n'
            "```html\n"
            '<iframe src="https://example.com"></iframe>\n'
            "<script>console.log('example');</script>\n"
            "```"
        )
        cleaned = sanitize_comment_markdown(md)
        assert cleaned == md

    def test_preserves_safe_markdown_links_including_balanced_parens(self):
        md = "Read [Python (docs)](https://en.wikipedia.org/wiki/Python_(programming_language))."
        cleaned = sanitize_comment_markdown(md)
        assert cleaned == md


@pytest.mark.django_db
class TestCommentModelAndSerializerSanitization:
    def test_models_sanitize_content_before_database_persistence(self):
        User = get_user_model()
        user = User.objects.create(username="sanitizer_user")
        lesson = Lesson.objects.create(
            title="Sanitizer Lesson",
            slug="sanitizer-lesson",
            summary="Summary",
            content="Body",
            difficulty="beginner",
        )
        xss_payload = (
            '**Good** note <iframe src="https://evil.test"></iframe> '
            "[link](javascript:alert(1))"
        )

        comment = Comment.objects.create(user=user, lesson=lesson, content=xss_payload)
        thread = LessonThread.objects.create(
            user=user, lesson=lesson, title="Help", content=xss_payload
        )
        thread_comment = LessonComment.objects.create(
            user=user, thread=thread, content=xss_payload
        )
        feedback = LessonFeedback.objects.create(
            user=user, lesson=lesson, rating=5, comment=xss_payload
        )

        for saved in (
            comment.content,
            thread.content,
            thread_comment.content,
            feedback.comment,
        ):
            assert "<iframe" not in saved.lower()
            assert "javascript:" not in saved.lower()
            assert "**Good**" in saved

    def test_feedback_serializers_sanitize_comment(self):
        User = get_user_model()
        user = User.objects.create(username="serializer_user")
        lesson = Lesson.objects.create(
            title="Feedback Lesson",
            slug="feedback-lesson",
            summary="Summary",
            content="Body",
            difficulty="beginner",
        )

        class FakeRequest:
            def __init__(self, req_user):
                self.user = req_user

        create_serializer = LessonFeedbackCreateSerializer(
            data={
                "rating": 4,
                "comment": "<script>alert(1)</script> [ok](https://example.com) [bad](data:text/html,hi)",
            },
            context={"request": FakeRequest(user), "lesson_slug": lesson.slug},
        )
        assert create_serializer.is_valid(), create_serializer.errors
        cleaned_comment = create_serializer.validated_data["comment"]
        assert "<script" not in cleaned_comment.lower()
        assert "data:text/html" not in cleaned_comment.lower()
        assert "https://example.com" in cleaned_comment

        update_serializer = LessonFeedbackSerializer(
            data={"comment": '<iframe src="x"></iframe> **clean**'},
            partial=True,
        )
        assert update_serializer.is_valid(), update_serializer.errors
        assert "<iframe" not in update_serializer.validated_data["comment"].lower()
        assert "**clean**" in update_serializer.validated_data["comment"]

        plain_serializer = LessonFeedbackSerializer(
            data={"comment": "Clear & helpful, 2 < 3 steps"},
            partial=True,
        )
        assert plain_serializer.is_valid(), plain_serializer.errors
        assert (
            plain_serializer.validated_data["comment"] == "Clear & helpful, 2 < 3 steps"
        )
