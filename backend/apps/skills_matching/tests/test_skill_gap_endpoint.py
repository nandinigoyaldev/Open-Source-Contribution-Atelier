"""Tests for the personalized skill gap analysis endpoint."""

import pytest
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APIClient

from apps.content.models import Lesson
from apps.content.models import Organization as ContentOrganization
from apps.progress.models import LessonProgress, QuizAttempt

User = get_user_model()
SKILL_GAP_ME_URL = "/api/skills-matching/skill-gap-analysis/me/"


@pytest.fixture
def learner(db):
    return User._default_manager.create_user(
        username="skill_learner",
        email="skill_learner@example.com",
        password="LearnerPassword123!",
    )


def test_skill_gap_requires_authentication(db):
    client = APIClient()
    resp = client.get(SKILL_GAP_ME_URL)
    assert resp.status_code == status.HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
def test_skill_gap_empty_history_returns_onboarding_response(learner):
    Lesson.objects.create(
        title="Python Basics",
        slug="python-basics-gap",
        summary="Learn Python",
        content="Content",
        category="python",
        difficulty="beginner",
    )

    client = APIClient()
    client.force_authenticate(user=learner)
    resp = client.get(SKILL_GAP_ME_URL, {"role": "backend"})

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["onboarding"] is True
    assert resp.data["role"] == "backend"
    assert resp.data["proficiency"] == {}
    assert len(resp.data["gaps"]) > 0
    python_gap = next(g for g in resp.data["gaps"] if g["skill"] == "python")
    assert len(python_gap["suggested_lessons"]) == 1
    assert python_gap["suggested_lessons"][0]["slug"] == "python-basics-gap"


@pytest.mark.django_db
def test_skill_gap_aggregates_progress_and_ranks_gaps(learner):
    py_lesson_done = Lesson.objects.create(
        title="Python Done",
        slug="python-done-gap",
        summary="Done",
        content="Content",
        category="python",
        difficulty="beginner",
    )
    py_lesson_next = Lesson.objects.create(
        title="Python Next",
        slug="python-next-gap",
        summary="Next",
        content="Content",
        category="python",
        difficulty="intermediate",
    )
    django_lesson = Lesson.objects.create(
        title="Django Models",
        slug="django-models-gap",
        summary="Django",
        content="Content",
        category="django",
        difficulty="beginner",
    )

    LessonProgress.objects.create(
        user=learner, lesson=py_lesson_done, completed=True, score=50
    )
    QuizAttempt.objects.create(
        user=learner,
        question_id="python-q1",
        question_text="What is a list?",
        selected_answer="A",
        correct_answer="A",
        is_correct=True,
    )

    client = APIClient()
    client.force_authenticate(user=learner)
    resp = client.get(SKILL_GAP_ME_URL, {"role": "backend"})

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["onboarding"] is False
    # Python proficiency = 50 (lesson) + 40 (100% quiz * 0.4) = 90 >= target 85 -> no gap
    assert resp.data["proficiency"]["python"] == 90.0
    gap_skills = [g["skill"] for g in resp.data["gaps"]]
    assert "python" not in gap_skills
    assert "django" in gap_skills

    django_gap = next(g for g in resp.data["gaps"] if g["skill"] == "django")
    assert django_gap["gap"] == 80.0
    assert [l["id"] for l in django_gap["suggested_lessons"]] == [django_lesson.id]
    assert py_lesson_next.id != py_lesson_done.id


@pytest.mark.django_db
def test_skill_gap_rejects_unknown_role(learner):
    client = APIClient()
    client.force_authenticate(user=learner)
    resp = client.get(SKILL_GAP_ME_URL, {"role": "unknown_role"})

    assert resp.status_code == status.HTTP_400_BAD_REQUEST
    assert resp.data["error"] == "invalid_role"
    assert "backend" in resp.data["available_roles"]


@pytest.mark.django_db
def test_skill_gap_maps_curriculum_categories_and_quiz_lessons(learner):
    git_done = Lesson.objects.create(
        title="Git Three Trees",
        slug="level-2-git-three-trees-and-status",
        summary="Git",
        content="Content",
        category="Level 2 — Git Fundamentals",
        difficulty="beginner",
    )
    git_next = Lesson.objects.create(
        title="Branching",
        slug="level-2-branching-and-switching",
        summary="Branches",
        content="Content",
        category="Level 2 — Git Fundamentals",
        difficulty="beginner",
    )
    cicd_lesson = Lesson.objects.create(
        title="Code Reviews & CI/CD",
        slug="code-reviews-and-cicd",
        summary="CI/CD",
        content="Content",
        category="CI-CD",
        difficulty="intermediate",
    )

    LessonProgress.objects.create(
        user=learner, lesson=git_done, completed=True, score=45
    )
    QuizAttempt.objects.create(
        user=learner,
        question_id="code-reviews-and-cicd-q0",
        question_text="What is CI?",
        selected_answer="A",
        correct_answer="A",
        is_correct=True,
    )

    client = APIClient()
    client.force_authenticate(user=learner)
    resp = client.get(SKILL_GAP_ME_URL, {"role": "open_source"})

    assert resp.status_code == status.HTTP_200_OK
    assert resp.data["proficiency"]["git"] == 45.0
    assert resp.data["proficiency"]["ci_cd"] == 40.0
    assert "code" not in resp.data["proficiency"]

    git_gap = next(g for g in resp.data["gaps"] if g["skill"] == "git")
    assert [l["id"] for l in git_gap["suggested_lessons"]] == [git_next.id]

    cicd_gap = next(g for g in resp.data["gaps"] if g["skill"] == "ci_cd")
    assert [l["id"] for l in cicd_gap["suggested_lessons"]] == [cicd_lesson.id]


@pytest.mark.django_db
def test_skill_gap_excludes_other_organization_lessons(learner):
    other_org = ContentOrganization.objects.create(
        name="Private Org",
        slug="private-org",
    )
    public_lesson = Lesson.objects.create(
        title="Public Python",
        slug="public-python-gap",
        summary="Public",
        content="Content",
        category="python",
        difficulty="beginner",
    )
    Lesson.objects.create(
        title="Private Python",
        slug="private-python-gap",
        summary="Private",
        content="Content",
        category="python",
        difficulty="beginner",
        organization=other_org,
    )

    client = APIClient()
    client.force_authenticate(user=learner)
    resp = client.get(SKILL_GAP_ME_URL, {"role": "backend"})

    assert resp.status_code == status.HTTP_200_OK
    python_gap = next(g for g in resp.data["gaps"] if g["skill"] == "python")
    assert [l["id"] for l in python_gap["suggested_lessons"]] == [public_lesson.id]
