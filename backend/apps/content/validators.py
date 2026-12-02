"""Validation rules for lesson slugs (#3745)."""

import re
from typing import List

from django.core.exceptions import ValidationError

# Lowercase letters and digits, joined by single hyphens: intro-to-git, level-1-licenses.
LESSON_SLUG_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def slug_problems(slug: str) -> List[str]:
    """Say what is wrong with a slug, in plain words. An empty list means it is valid."""
    if not slug:
        return ["empty"]
    if LESSON_SLUG_RE.fullmatch(slug):
        return []

    problems = []
    if any(char.isupper() for char in slug):
        problems.append("uppercase")
    if " " in slug:
        problems.append("space")
    if slug.startswith("-"):
        problems.append("starts with a hyphen")
    if slug.endswith("-"):
        problems.append("ends with a hyphen")
    if "--" in slug:
        problems.append("two hyphens in a row")
    if re.search(r"[^A-Za-z0-9\- ]", slug):
        problems.append("other character")
    return problems or ["not lowercase kebab-case"]


def validate_lesson_slug(value: str) -> None:
    """Reject anything that is not lowercase kebab-case, so lesson URLs stay routable."""
    if slug_problems(value):
        raise ValidationError(
            "Enter a lowercase slug of letters and numbers separated by single "
            "hyphens, for example intro-to-git.",
            code="invalid_lesson_slug",
        )
