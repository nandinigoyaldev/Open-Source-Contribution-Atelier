import hashlib
import hmac
import json
import uuid
from datetime import timezone as datetime_timezone
from html import escape

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.progress.models import LessonProgress, MintedBadge

SCORE_DEFINITION = (
    "Sum of this user's completed LessonProgress.score values at badge mint time."
)
SIGNED_METADATA_FIELDS = (
    "badge_uuid",
    "user_handle",
    "badge_name",
    "badge_slug",
    "issued_at",
    "score",
    "score_definition",
)


def _signing_key():
    key = getattr(settings, "BADGE_SIGNING_KEY", None) or settings.SECRET_KEY
    if not key:
        raise ImproperlyConfigured(
            "A badge signing key or Django SECRET_KEY is required."
        )
    return key.encode("utf-8")


def _canonical_metadata(metadata):
    return json.dumps(
        metadata, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _timestamp(value):
    if timezone.is_naive(value):
        value = timezone.make_aware(value, datetime_timezone.utc)
    return (
        value.astimezone(datetime_timezone.utc)
        .isoformat(timespec="microseconds")
        .replace("+00:00", "Z")
    )


def _signature(metadata):
    return hmac.new(
        _signing_key(), _canonical_metadata(metadata), hashlib.sha256
    ).hexdigest()


def _escape_svg_text(value):
    text = str(value)
    xml_safe_text = "".join(
        character
        for character in text
        if ord(character) in (0x9, 0xA, 0xD)
        or 0x20 <= ord(character) <= 0xD7FF
        or 0xE000 <= ord(character) <= 0xFFFD
        or 0x10000 <= ord(character) <= 0x10FFFF
    )
    return escape(xml_safe_text, quote=True)


@transaction.atomic
def mint_badge_artifact(user_badge):
    """Create the immutable signed snapshot for an earned badge, once."""
    existing = MintedBadge.objects.filter(user_badge=user_badge).first()
    if existing is not None:
        return existing

    badge_uuid = uuid.uuid4()
    issued_at = user_badge.earned_at
    total_score = (
        LessonProgress.objects.filter(user=user_badge.user, completed=True).aggregate(
            total=Sum("score")
        )["total"]
        or 0
    )
    metadata = {
        "badge_uuid": str(badge_uuid),
        "user_handle": user_badge.user.get_username(),
        "badge_name": user_badge.badge.name,
        "badge_slug": user_badge.badge.slug,
        "issued_at": _timestamp(issued_at),
        "score": total_score,
        "score_definition": SCORE_DEFINITION,
    }
    signature = _signature(metadata)
    artifact, _ = MintedBadge.objects.get_or_create(
        user_badge=user_badge,
        defaults={
            "badge_uuid": badge_uuid,
            "score": total_score,
            "metadata": metadata,
            "signature": signature,
            "issued_at": issued_at,
        },
    )
    return artifact


def render_badge_svg(metadata, signature):
    """Render a deterministic SVG; all metadata text is escaped for XML."""
    escaped = {key: _escape_svg_text(metadata[key]) for key in SIGNED_METADATA_FIELDS}
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="600" height="320" viewBox="0 0 600 320" role="img" aria-labelledby="title description" data-badge-uuid="{escaped['badge_uuid']}" data-user-handle="{escaped['user_handle']}" data-badge-name="{escaped['badge_name']}" data-score="{escaped['score']}" data-issued-at="{escaped['issued_at']}" data-signature="{_escape_svg_text(signature)}">
  <title id="title">{escaped['badge_name']}</title>
  <desc id="description">{escaped['badge_name']} earned by {escaped['user_handle']}</desc>
  <rect width="600" height="320" rx="24" fill="#17132b"/>
  <path d="M300 24 318 39 342 37 353 59 376 66 380 91 399 106 392 130 402 152 387 172 386 197 362 207 350 230 325 229 305 247 282 236 258 243 242 222 217 217 210 193 188 179 196 154 184 132 200 112 202 87 225 75 237 52 262 55 281 38Z" fill="#6d55c9" stroke="#ad9cff" stroke-width="4"/>
  <circle cx="300" cy="142" r="67" fill="#f3c969"/>
  <path d="m300 91 15 31 34 5-25 24 6 34-30-16-30 16 6-34-25-24 34-5Z" fill="#4a347e"/>
  <text x="300" y="270" text-anchor="middle" fill="#ffffff" font-family="Arial, sans-serif" font-size="24" font-weight="700" data-field="badge_name">{escaped['badge_name']}</text>
  <text x="300" y="298" text-anchor="middle" fill="#ded8f5" font-family="Arial, sans-serif" font-size="15" data-field="user_handle">{escaped['user_handle']}</text>
  <text x="32" y="44" fill="#ffffff" font-family="Arial, sans-serif" font-size="13" data-field="score">Score: {escaped['score']}</text>
  <text x="568" y="44" text-anchor="end" fill="#ded8f5" font-family="Arial, sans-serif" font-size="12" data-field="issued_at">{escaped['issued_at']}</text>
  <metadata data-field="badge_uuid">{escaped['badge_uuid']}</metadata>
</svg>"""


def render_badge_png(svg_content):
    """Rasterize an SVG with Skia, which bundles its rendering engine."""
    import skia

    stream = skia.MemoryStream.MakeCopy(svg_content.encode("utf-8"))
    document = skia.SVGDOM.MakeFromStream(stream)
    if document is None:
        raise ValueError("Could not parse the generated badge SVG.")

    surface = skia.Surface.MakeRasterN32Premul(600, 320)
    if surface is None:
        raise RuntimeError("Could not create a raster surface for the badge.")
    document.setContainerSize(skia.Size(600, 320))
    document.render(surface.getCanvas())
    png_data = surface.makeImageSnapshot().encodeToData()
    if png_data is None:
        raise RuntimeError("Could not encode the badge as PNG.")
    return bytes(png_data)


def verify_badge_artifact(artifact, svg_content=None):
    """Check the stored canonical snapshot and, when provided, its exact SVG."""
    if artifact.is_revoked or not isinstance(artifact.metadata, dict):
        return False
    metadata = artifact.metadata
    if any(field not in metadata for field in SIGNED_METADATA_FIELDS):
        return False
    if (
        metadata["badge_uuid"] != str(artifact.badge_uuid)
        or metadata["score"] != artifact.score
        or metadata["issued_at"] != _timestamp(artifact.issued_at)
    ):
        return False

    expected_signature = _signature(metadata)
    if not hmac.compare_digest(expected_signature, artifact.signature):
        return False

    expected_svg = render_badge_svg(metadata, artifact.signature)
    return svg_content is None or hmac.compare_digest(
        svg_content.encode("utf-8"), expected_svg.encode("utf-8")
    )
