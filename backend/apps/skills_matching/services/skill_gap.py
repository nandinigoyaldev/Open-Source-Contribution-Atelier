"""Skill gap analysis service aggregating user lesson and quiz progress."""

import re
from collections import defaultdict
from typing import Any, Dict, List, Optional

from django.db.models import Q

from apps.content.models import Lesson
from apps.progress.models import LessonProgress, QuizAttempt

ROLE_PROFILES: Dict[str, Dict[str, int]] = {
    "open_source": {
        "git": 80,
        "testing": 70,
        "python": 70,
        "ci_cd": 60,
    },
    "backend": {
        "python": 85,
        "django": 80,
        "testing": 75,
        "security": 70,
        "databases": 70,
    },
    "frontend": {
        "typescript": 80,
        "react": 80,
        "accessibility": 70,
        "testing": 70,
    },
    "fullstack": {
        "python": 75,
        "django": 70,
        "typescript": 75,
        "react": 75,
        "testing": 70,
    },
}

ALL_ROLE_SKILLS = {
    skill for profile in ROLE_PROFILES.values() for skill in profile
}

CATEGORY_SKILL_ALIASES: Dict[str, str] = {
    "cicd": "ci_cd",
    "ci_cd": "ci_cd",
    "level_2_—_git_fundamentals": "git",
    "level_2_git_fundamentals": "git",
    "git_fundamentals": "git",
    "level_3_—_github_mechanics": "git",
    "level_3_github_mechanics": "git",
    "level_5_—_the_contribution_workflow": "git",
    "level_6_—_pull_requests_&_code_review": "ci_cd",
    "level_6_pull_requests_and_code_review": "ci_cd",
    "level_7_—_real_world_oss_skills": "testing",
    "code_reviews_and_cicd": "ci_cd",
}

_QUIZ_SUFFIX_RE = re.compile(r"-q\d+$")


def _normalize_skill(raw: str) -> str:
    return raw.strip().lower().replace("-", "_").replace(" ", "_")


def _map_to_skill(raw: str) -> str:
    normalized = _normalize_skill(raw)
    if normalized in ALL_ROLE_SKILLS:
        return normalized
    if normalized in CATEGORY_SKILL_ALIASES:
        return CATEGORY_SKILL_ALIASES[normalized]
    if "ci_cd" in normalized or "cicd" in normalized:
        return "ci_cd"
    if "git" in normalized:
        return "git"
    if "test" in normalized:
        return "testing"
    if "python" in normalized:
        return "python"
    if "django" in normalized:
        return "django"
    if "typescript" in normalized:
        return "typescript"
    if "react" in normalized:
        return "react"
    if "security" in normalized:
        return "security"
    if "database" in normalized:
        return "databases"
    if "accessibility" in normalized or "a11y" in normalized:
        return "accessibility"
    return normalized


def _resolve_lesson_skill(category: Optional[str], slug: Optional[str] = None) -> str:
    if category and category.strip().lower() != "general":
        mapped = _map_to_skill(category)
        if mapped in ALL_ROLE_SKILLS:
            return mapped
    if slug:
        slug_mapped = _map_to_skill(slug)
        if slug_mapped in ALL_ROLE_SKILLS:
            return slug_mapped
    return _map_to_skill(category or "general")


def _visible_lessons_queryset(user: Any):
    user_org = getattr(user, "organization", None)
    if user_org is not None:
        return Lesson.objects.filter(
            Q(organization__isnull=True) | Q(organization__name=user_org.name)
        )
    return Lesson.objects.filter(organization__isnull=True)


def compute_user_skill_proficiency(user: Any) -> Dict[str, float]:
    """Derive per-skill proficiency scores (0-100) from completed lessons and quizzes."""
    scores: Dict[str, float] = defaultdict(float)

    completed_lessons = LessonProgress.objects.filter(
        user=user, completed=True
    ).select_related("lesson")
    for progress in completed_lessons:
        skill = _resolve_lesson_skill(progress.lesson.category, progress.lesson.slug)
        lesson_points = max(float(progress.score or 0), 35.0)
        scores[skill] = min(100.0, scores[skill] + min(lesson_points, 50.0))

    quiz_attempts = list(QuizAttempt.objects.filter(user=user))
    if quiz_attempts:
        stripped_slugs = {
            _QUIZ_SUFFIX_RE.sub("", attempt.question_id)
            for attempt in quiz_attempts
            if attempt.question_id
        }
        lessons_by_slug = {
            lesson.slug: lesson
            for lesson in Lesson.objects.filter(slug__in=stripped_slugs).only(
                "slug", "category"
            )
        }
        grouped: Dict[str, List[bool]] = defaultdict(list)
        for attempt in quiz_attempts:
            lesson_slug = _QUIZ_SUFFIX_RE.sub("", attempt.question_id or "")
            lesson = lessons_by_slug.get(lesson_slug)
            if lesson is not None:
                skill = _resolve_lesson_skill(lesson.category, lesson.slug)
            elif lesson_slug:
                skill = _map_to_skill(lesson_slug)
            else:
                skill = "general"
            grouped[skill].append(bool(attempt.is_correct))

        for skill, outcomes in grouped.items():
            accuracy = (sum(1 for ok in outcomes if ok) / len(outcomes)) * 100.0
            scores[skill] = min(100.0, round(scores[skill] + accuracy * 0.4, 2))

    return {skill: round(val, 2) for skill, val in scores.items()}


def analyze_skill_gaps(user: Any, role: str = "fullstack") -> Dict[str, Any]:
    """Compare user proficiency against a target role profile and rank gaps."""
    normalized_role = _normalize_skill(role or "fullstack")
    if normalized_role not in ROLE_PROFILES:
        raise ValueError(f"Unknown target role: {role}")

    profile = ROLE_PROFILES[normalized_role]
    completed_lesson_ids = set(
        LessonProgress.objects.filter(user=user, completed=True).values_list(
            "lesson_id", flat=True
        )
    )
    has_quiz_history = QuizAttempt.objects.filter(user=user).exists()
    is_empty_history = not completed_lesson_ids and not has_quiz_history

    proficiency = {} if is_empty_history else compute_user_skill_proficiency(user)

    uncompleted_by_skill: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    candidate_lessons = (
        _visible_lessons_queryset(user)
        .exclude(id__in=completed_lesson_ids)
        .order_by("order", "id")
        .values("id", "title", "slug", "category", "difficulty", "estimated_minutes")
    )
    for lesson in candidate_lessons:
        mapped_skill = _resolve_lesson_skill(lesson["category"], lesson["slug"])
        if mapped_skill in profile and len(uncompleted_by_skill[mapped_skill]) < 3:
            uncompleted_by_skill[mapped_skill].append(
                {
                    "id": lesson["id"],
                    "title": lesson["title"],
                    "slug": lesson["slug"],
                    "difficulty": lesson["difficulty"],
                    "estimated_minutes": lesson["estimated_minutes"],
                }
            )

    gaps: List[Dict[str, Any]] = []
    for skill, target_score in profile.items():
        current_score = proficiency.get(skill, 0.0)
        gap_score = round(max(0.0, target_score - current_score), 2)
        if gap_score <= 0:
            continue

        gaps.append(
            {
                "skill": skill,
                "current_proficiency": current_score,
                "target_proficiency": float(target_score),
                "gap": gap_score,
                "suggested_lessons": uncompleted_by_skill.get(skill, []),
            }
        )

    gaps.sort(
        key=lambda item: (-item["gap"], -item["target_proficiency"], item["skill"])
    )

    return {
        "role": normalized_role,
        "available_roles": sorted(ROLE_PROFILES.keys()),
        "onboarding": is_empty_history,
        "message": (
            "Complete your first lesson or quiz to unlock personalized skill proficiency tracking."
            if is_empty_history
            else "Skill gaps ranked against your target role profile."
        ),
        "proficiency": proficiency,
        "gaps": gaps,
    }
