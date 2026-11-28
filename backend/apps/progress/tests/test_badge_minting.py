import hashlib
import hmac
import json
import uuid

import pytest
from django.conf import settings
from django.contrib.auth.models import User
from django.urls import reverse
from rest_framework.test import APIClient

from apps.content.models import Lesson
from apps.progress.badge_evaluator import BadgeEvaluator
from apps.progress.models import Badge, LessonProgress, MintedBadge, UserBadge
from apps.progress.services.badge_generator import (
    mint_badge_artifact,
    render_badge_svg,
    verify_badge_artifact,
)


@pytest.fixture(autouse=True)
def use_test_badge_signing_key(settings):
    settings.BADGE_SIGNING_KEY = "test-badge-signing-key"


@pytest.mark.django_db
class TestBadgeMinting:
    def setup_method(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            username='learner<&" onload="badé',
            password="password123",
        )
        self.badge = Badge.objects.create(
            name='First <Badge> "Honors"',
            slug="first-honors",
            description="A test badge.",
        )
        self.lesson = Lesson.objects.create(
            title="Completed lesson",
            slug="completed-lesson",
        )
        incomplete_lesson = Lesson.objects.create(
            title="Incomplete lesson",
            slug="incomplete-lesson",
        )
        LessonProgress.objects.bulk_create(
            [
                LessonProgress(
                    user=self.user,
                    lesson=self.lesson,
                    completed=True,
                    score=87,
                ),
                LessonProgress(
                    user=self.user,
                    lesson=incomplete_lesson,
                    completed=False,
                    score=900,
                ),
            ]
        )
        self.user_badge = UserBadge.objects.create(user=self.user, badge=self.badge)
        self.artifact = MintedBadge.objects.get(user_badge=self.user_badge)

    def test_artifact_contains_trusted_score_snapshot_and_valid_signature(self):
        artifact = self.artifact

        assert artifact.score == 87
        assert artifact.metadata["score"] == 87
        assert artifact.metadata["score_definition"].startswith(
            "Sum of this user's completed LessonProgress.score"
        )
        assert artifact.metadata["user_handle"] == self.user.username
        assert artifact.metadata["badge_name"] == self.badge.name
        assert artifact.metadata["issued_at"]
        assert len(artifact.signature) == 64
        canonical_metadata = json.dumps(
            artifact.metadata,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        expected_signature = hmac.new(
            settings.BADGE_SIGNING_KEY.encode("utf-8"),
            canonical_metadata,
            hashlib.sha256,
        ).hexdigest()
        assert hmac.compare_digest(artifact.signature, expected_signature)
        assert verify_badge_artifact(artifact)

        other_badge = Badge.objects.create(
            name="Second badge",
            slug="second-badge",
            description="Another test badge.",
        )
        other_user_badge = UserBadge.objects.create(user=self.user, badge=other_badge)
        other_artifact = MintedBadge.objects.get(user_badge=other_user_badge)
        assert artifact.badge_uuid != other_artifact.badge_uuid

    def test_minting_and_badge_evaluation_are_idempotent(self):
        original_uuid = self.artifact.badge_uuid
        original_signature = self.artifact.signature

        artifact = mint_badge_artifact(self.user_badge)
        LessonProgress.objects.filter(user=self.user, lesson=self.lesson).update(
            score=99
        )
        repeated = mint_badge_artifact(self.user_badge)

        assert repeated.pk == artifact.pk == self.artifact.pk
        assert repeated.badge_uuid == original_uuid
        assert repeated.signature == original_signature
        assert repeated.score == 87
        assert MintedBadge.objects.filter(user_badge=self.user_badge).count() == 1

        evaluator_user = User.objects.create_user(
            username="evaluator-learner",
            password="password123",
        )
        first_steps_lesson = Lesson.objects.create(
            title="First step",
            slug="first-steps-test-lesson",
        )
        LessonProgress.objects.bulk_create(
            [
                LessonProgress(
                    user=evaluator_user,
                    lesson=first_steps_lesson,
                    completed=True,
                    score=42,
                )
            ]
        )

        BadgeEvaluator.evaluate(evaluator_user)
        earned = UserBadge.objects.get(user=evaluator_user, badge__slug="first-steps")
        first_artifact = MintedBadge.objects.get(user_badge=earned)
        BadgeEvaluator.evaluate(evaluator_user)
        first_artifact.refresh_from_db()

        assert MintedBadge.objects.filter(user_badge=earned).count() == 1
        assert first_artifact.score == 42

    @pytest.mark.parametrize(
        ("old_value", "new_value"),
        [
            (
                'data-user-handle="learner&lt;&amp;&quot; onload=&quot;badé"',
                'data-user-handle="attacker"',
            ),
            ('data-score="87"', 'data-score="88"'),
            (
                'data-badge-name="First &lt;Badge&gt; &quot;Honors&quot;"',
                'data-badge-name="Altered badge"',
            ),
        ],
    )
    def test_modified_svg_fields_fail_verification(self, old_value, new_value):
        svg = render_badge_svg(self.artifact.metadata, self.artifact.signature)

        assert old_value in svg
        assert verify_badge_artifact(self.artifact, svg)
        assert not verify_badge_artifact(
            self.artifact, svg.replace(old_value, new_value, 1)
        )

    def test_svg_escapes_user_controlled_content(self):
        svg = render_badge_svg(self.artifact.metadata, self.artifact.signature)

        assert "<script>" not in svg
        assert "&lt;" in svg
        assert "&amp;" in svg
        invalid_xml_metadata = dict(self.artifact.metadata)
        invalid_xml_metadata["user_handle"] = "learner\x00<&"
        safe_svg = render_badge_svg(invalid_xml_metadata, self.artifact.signature)
        assert "\x00" not in safe_svg
        assert "learner&lt;&amp;" in safe_svg

    def test_public_verification_handles_valid_invalid_missing_and_revoked_badges(self):
        url = reverse(
            "badge-verify",
            kwargs={"badge_uuid": str(self.artifact.badge_uuid)},
        )
        response = self.client.get(url)
        assert response.status_code == 200
        assert response.data["is_authentic"] is True
        assert response.data["verification_status"] == "valid"
        assert response.data["badge"]["score"] == 87

        invalid_uuid = self.client.get("/api/progress/badges/verify/not-a-uuid/")
        assert invalid_uuid.status_code == 400
        assert invalid_uuid.data["is_authentic"] is False

        missing = self.client.get(
            reverse("badge-verify", kwargs={"badge_uuid": str(uuid.uuid4())})
        )
        assert missing.status_code == 404
        assert missing.data["is_authentic"] is False

        self.artifact.is_revoked = True
        self.artifact.save(update_fields=["is_revoked"])
        revoked = self.client.get(url)
        assert revoked.status_code == 200
        assert revoked.data["is_authentic"] is False
        assert revoked.data["verification_status"] == "revoked"

    def test_public_verification_detects_stored_metadata_and_signature_tampering(self):
        url = reverse(
            "badge-verify",
            kwargs={"badge_uuid": str(self.artifact.badge_uuid)},
        )
        self.artifact.metadata["score"] = 999
        self.artifact.save(update_fields=["metadata"])

        response = self.client.get(url)
        assert response.status_code == 200
        assert response.data["is_authentic"] is False
        assert response.data["verification_status"] == "invalid_signature"

    def test_svg_and_png_exports_and_open_graph_preview_are_public(self):
        export_url = reverse(
            "badge-export",
            kwargs={"badge_uuid": str(self.artifact.badge_uuid)},
        )
        svg_response = self.client.get(export_url)
        assert svg_response.status_code == 200
        assert svg_response["Content-Type"].startswith("image/svg+xml")
        assert b"<svg" in svg_response.content

        png_response = self.client.get(export_url, {"format": "png"})
        assert png_response.status_code == 200
        assert png_response["Content-Type"].startswith("image/png")
        assert png_response.content.startswith(b"\x89PNG\r\n\x1a\n")

        preview_url = reverse(
            "badge-preview",
            kwargs={"badge_uuid": str(self.artifact.badge_uuid)},
        )
        preview_response = self.client.get(preview_url)
        assert preview_response.status_code == 200
        assert preview_response["Content-Type"].startswith("text/html")
        assert b"og:title" in preview_response.content
        assert b"og:description" in preview_response.content
        assert b"og:image" in preview_response.content
        assert export_url.encode("utf-8") in preview_response.content
        assert self.client.get(export_url, {"format": "png"}).status_code == 200

    def test_invalid_export_format_is_rejected(self):
        export_url = reverse(
            "badge-export",
            kwargs={"badge_uuid": str(self.artifact.badge_uuid)},
        )

        response = self.client.get(export_url, {"format": "gif"})

        assert response.status_code == 400
