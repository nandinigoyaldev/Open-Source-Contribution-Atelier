import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.content.models import Lesson, Organization
from apps.content.services.lesson_search import LessonSearchService
from apps.search.models import SearchDocument

User = get_user_model()


@pytest.fixture
def org_alpha(db):
    return Organization.objects.create(name="Alpha Corp", slug="alpha-corp")


@pytest.fixture
def org_beta(db):
    return Organization.objects.create(name="Beta Inc", slug="beta-inc")


@pytest.fixture
def user_alpha(db, org_alpha):
    user = User.objects.create_user(
        username="alpha_user", email="alpha@example.com", password="password123"
    )
    user.organization = org_alpha
    user.save()
    return user


@pytest.fixture
def staff_user(db):
    return User.objects.create_superuser(
        username="admin_user", email="admin@example.com", password="password123"
    )


@pytest.fixture
def sample_lessons(db, org_alpha, org_beta):
    # Public lessons
    l1 = Lesson.objects.create(
        title="Git Rebase Essentials",
        slug="git-rebase-essentials",
        summary="A comprehensive guide to interactive git rebase workflow.",
        content="Git rebase allows you to rewrite commit history cleanly.",
        category="git",
        difficulty="intermediate",
        organization=None,
    )
    l2 = Lesson.objects.create(
        title="Advanced Git Branching",
        slug="advanced-git-branching",
        summary="Learn topic branching strategies.",
        content="You can squash commits using git rebase when merging branches.",
        category="git",
        difficulty="advanced",
        organization=None,
    )
    # Organization Alpha lesson
    l3 = Lesson.objects.create(
        title="Alpha Internal CI Pipeline Rebase",
        slug="alpha-ci-rebase",
        summary="Internal git rebase conventions for Alpha developers.",
        content="Only Alpha employees should follow this custom deployment workflow.",
        category="devops",
        difficulty="advanced",
        organization=org_alpha,
    )
    # Organization Beta lesson
    l4 = Lesson.objects.create(
        title="Beta Security Protocol",
        slug="beta-security-protocol",
        summary="Confidential guidelines for Beta Inc staff.",
        content="Git rebase is strictly prohibited in our production branch.",
        category="security",
        difficulty="advanced",
        organization=org_beta,
    )
    return [l1, l2, l3, l4]


@pytest.mark.django_db
class TestLessonSearch:
    def test_search_service_permission_isolation(
        self, sample_lessons, user_alpha, staff_user
    ):
        """Validates multi-tenant permission isolation."""
        # 1. Anonymous user: should only see public lessons (l1, l2)
        anon_res = LessonSearchService.search("rebase", user=None)
        anon_slugs = {r["slug"] for r in anon_res["results"]}
        assert "git-rebase-essentials" in anon_slugs
        assert "advanced-git-branching" in anon_slugs
        assert "alpha-ci-rebase" not in anon_slugs
        assert "beta-security-protocol" not in anon_slugs

        # 2. Alpha user: should see public lessons + Alpha lesson (l1, l2, l3), but NOT Beta lesson (l4)
        alpha_res = LessonSearchService.search("rebase", user=user_alpha)
        alpha_slugs = {r["slug"] for r in alpha_res["results"]}
        assert "git-rebase-essentials" in alpha_slugs
        assert "alpha-ci-rebase" in alpha_slugs
        assert "beta-security-protocol" not in alpha_slugs

        # 3. Staff user: should see all lessons matching query
        staff_res = LessonSearchService.search("rebase", user=staff_user)
        staff_slugs = {r["slug"] for r in staff_res["results"]}
        assert "git-rebase-essentials" in staff_slugs
        assert "alpha-ci-rebase" in staff_slugs
        assert "beta-security-protocol" in staff_slugs

    def test_search_weighted_ranking_title_over_body(self, sample_lessons):
        """Verifies title keyword match ranks higher than summary/content-only match."""
        res = LessonSearchService.search("Git Rebase Essentials", user=None)
        assert len(res["results"]) >= 1
        top_hit = res["results"][0]
        assert top_hit["slug"] == "git-rebase-essentials"
        assert top_hit["rank"] >= 0.5
        assert "title" in top_hit["matched_fields"]

    def test_pagination_and_deterministic_stability(self, sample_lessons):
        """Verifies pagination stability and repeatable ordering."""
        # Request page 1 with page_size=1
        page1_res = LessonSearchService.search("git", user=None, page=1, page_size=1)
        assert page1_res["count"] >= 2
        assert page1_res["total_pages"] >= 2
        assert len(page1_res["results"]) == 1

        first_hit_id = page1_res["results"][0]["id"]

        # Repeated request must be 100% identical and stable
        repeat_res = LessonSearchService.search("git", user=None, page=1, page_size=1)
        assert repeat_res["results"][0]["id"] == first_hit_id

        # Request page 2
        page2_res = LessonSearchService.search("git", user=None, page=2, page_size=1)
        assert len(page2_res["results"]) == 1
        second_hit_id = page2_res["results"][0]["id"]

        # Results across pages must not contain duplicates
        assert first_hit_id != second_hit_id

    def test_explainable_ranking_metadata(self, sample_lessons):
        """Verifies explainable ranking fields are exposed."""
        res = LessonSearchService.search("rebase", user=None, explain=True)
        assert res["count"] > 0
        hit = res["results"][0]
        assert "rank" in hit
        assert "matched_fields" in hit
        assert "headline_title" in hit
        assert "explain" in hit
        assert "meta" in res
        assert "explainable_strategy" in res["meta"]

    def test_reindex_lessons_management_command(self, sample_lessons):
        """Verifies the zero-downtime keyset reindex command."""
        # Dry run
        call_command("reindex_lessons", batch_size=2, dry_run=True)

        # Actual execution with check_drift
        call_command(
            "reindex_lessons", batch_size=2, check_drift=True, clean_stale=True
        )

        # Assert search documents are synced
        lesson_count = Lesson.objects.count()
        doc_count = SearchDocument.objects.filter(content_type_name="lesson").count()
        assert doc_count == lesson_count

    def test_dedicated_lesson_search_endpoint(self, sample_lessons, user_alpha):
        """Verifies /api/content/lessons/search/ HTTP endpoint."""
        client = APIClient()
        response = client.get(
            "/api/content/lessons/search/?q=rebase&page=1&page_size=10"
        )
        assert response.status_code == 200
        assert "count" in response.data
        assert "results" in response.data
        assert "meta" in response.data

        # Authenticated tenant search
        client.force_authenticate(user=user_alpha)
        auth_response = client.get("/api/content/lessons/search/?q=rebase")
        assert auth_response.status_code == 200
        slugs = {r["slug"] for r in auth_response.data["results"]}
        assert "alpha-ci-rebase" in slugs
        assert "beta-security-protocol" not in slugs
