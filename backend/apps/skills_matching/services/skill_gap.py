"""Skill gap analysis service aggregating user lesson and quiz progress."""

from collections import defaultdict
from typing import Any, Dict, List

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


def _normalize_skill(raw: str) -> str:
    return raw.strip().lower().replace("-", "_").replace(" ", "_")


def compute_user_skill_proficiency(user: Any) -> Dict[str, float]:
    """Derive per-skill proficiency scores (0-100) from completed lessons and quizzes."""
    scores: Dict[str, float] = defaultdict(float)

    completed_lessons = LessonProgress.objects.filter(
        user=user, completed=True
    ).select_related("lesson")
    for progress in completed_lessons:
        skill = _normalize_skill(progress.lesson.category or "general")
        lesson_points = max(float(progress.score or 0), 35.0)
        scores[skill] = min(100.0, scores[skill] + min(lesson_points, 50.0))

    quiz_attempts = list(QuizAttempt.objects.filter(user=user))
    if quiz_attempts:
        grouped: Dict[str, List[bool]] = defaultdict(list)
        for attempt in quiz_attempts:
            prefix = (
                attempt.question_id.split("-")[0]
                if "-" in attempt.question_id
                else "general"
            )
            grouped[_normalize_skill(prefix)].append(bool(attempt.is_correct))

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

    gaps: List[Dict[str, Any]] = []
    for skill, target_score in profile.items():
        current_score = proficiency.get(skill, 0.0)
        gap_score = round(max(0.0, target_score - current_score), 2)
        if gap_score <= 0:
            continue

        suggested = list(
            Lesson.objects.filter(category__iexact=skill)
            .exclude(id__in=completed_lesson_ids)
            .order_by("order", "id")
            .values("id", "title", "slug", "difficulty", "estimated_minutes")[:3]
        )
        gaps.append(
            {
                "skill": skill,
                "current_proficiency": current_score,
                "target_proficiency": float(target_score),
                "gap": gap_score,
                "suggested_lessons": suggested,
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
