"""Lesson slugs must be lowercase kebab-case (#3745)."""

import json
from io import StringIO

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management import CommandError, call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.content.models import Lesson
from apps.content.serializers import LessonSerializer
from apps.content.validators import slug_problems, validate_lesson_slug

User = get_user_model()

VALID_SLUGS = [
    "intro-git",
    "level-1-what-is-open-source",
    "a",
    "git2",
    "2fa-basics",
    "a-b-c-d",
]

INVALID_SLUGS = {
    "Intro-Git": "uppercase",
    "INTRO": "uppercase",
    "intro git": "space",
    " intro": "space",
    "-intro": "starts with a hyphen",
    "intro-": "ends with a hyphen",
    "-": "starts with a hyphen",
    "intro--git": "two hyphens in a row",
    "intro_git": "other character",
    "intro/git": "other character",
    "café": "other character",
    "intro\n": "other character",
    "": "empty",
}


def make_lesson(slug, **extra):
    fields = {
        "title": "A lesson",
        "slug": slug,
        "summary": "Short summary",
        "content": "Some content",
        "difficulty": "beginner",
    }
    fields.update(extra)
    return Lesson(**fields)


class SlugValidatorTests(TestCase):
    def test_accepts_lowercase_kebab_case(self):
        for slug in VALID_SLUGS:
            with self.subTest(slug=slug):
                validate_lesson_slug(slug)
                self.assertEqual(slug_problems(slug), [])

    def test_rejects_everything_else(self):
        for slug in INVALID_SLUGS:
            with self.subTest(slug=slug):
                with self.assertRaises(ValidationError):
                    validate_lesson_slug(slug)
                self.assertTrue(slug_problems(slug))

    def test_problems_name_the_mistake(self):
        for slug, expected in INVALID_SLUGS.items():
            with self.subTest(slug=slug):
                self.assertIn(expected, slug_problems(slug))

    def test_error_message_shows_an_example(self):
        with self.assertRaises(ValidationError) as caught:
            validate_lesson_slug("Bad Slug")
        self.assertIn("intro-to-git", caught.exception.messages[0])


class LessonModelSlugTests(TestCase):
    def test_full_clean_accepts_a_good_slug(self):
        make_lesson("intro-to-git").full_clean()

    def test_full_clean_reports_a_bad_slug_on_the_slug_field(self):
        for slug in ["Intro-Git", "intro git", "-intro", "intro-"]:
            with self.subTest(slug=slug):
                with self.assertRaises(ValidationError) as caught:
                    make_lesson(slug).full_clean()
                self.assertIn("slug", caught.exception.message_dict)

    def test_saving_directly_still_works_so_fixtures_can_load(self):
        # Django only runs validators in full_clean(); the check command finds these rows.
        lesson = make_lesson("Loaded From Fixture")
        lesson.save()
        self.assertTrue(Lesson.objects.filter(slug="Loaded From Fixture").exists())


class LessonSerializerSlugTests(TestCase):
    def payload(self, slug):
        return {
            "title": "A lesson",
            "slug": slug,
            "summary": "Short summary",
            "content": "Some content",
            "difficulty": "beginner",
        }

    def test_api_rejects_a_bad_slug(self):
        serializer = LessonSerializer(data=self.payload("Bad Slug"))
        self.assertFalse(serializer.is_valid())
        self.assertIn("slug", serializer.errors)

    def test_api_accepts_a_good_slug(self):
        serializer = LessonSerializer(data=self.payload("good-slug"))
        self.assertTrue(serializer.is_valid(), serializer.errors)


# The admin pages link hashed static files, which only exist after collectstatic.
PLAIN_STATIC = {
    **settings.STORAGES,
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@override_settings(STORAGES=PLAIN_STATIC)
class LessonAdminSlugTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="slug-admin", email="slug-admin@example.com", password="pw123456"
        )
        self.client = Client()
        self.client.force_login(self.admin)
        self.url = reverse("admin:content_lesson_add")

    def form(self, slug):
        return {
            "title": "A lesson",
            "slug": slug,
            "summary": "Short summary",
            "content": "Some content",
            "difficulty": "beginner",
            "category": "general",
            "estimated_minutes": 15,
            "order": 0,
            "learning_objectives": "[]",
            "tips": "[]",
        }

    def test_admin_shows_a_field_error_for_a_bad_slug_instead_of_a_500(self):
        response = self.client.post(self.url, self.form("Bad Slug"))

        self.assertEqual(response.status_code, 200)
        self.assertIn("slug", response.context["adminform"].form.errors)
        self.assertFalse(Lesson.objects.filter(slug="Bad Slug").exists())

    def test_admin_saves_a_good_slug(self):
        response = self.client.post(self.url, self.form("good-slug"))

        self.assertEqual(response.status_code, 302)
        self.assertTrue(Lesson.objects.filter(slug="good-slug").exists())


class CheckLessonSlugsCommandTests(TestCase):
    def run_command(self, *args):
        out = StringIO()
        call_command("check_lesson_slugs", *args, stdout=out)
        return out.getvalue()

    def test_reports_all_clear_when_every_slug_is_valid(self):
        make_lesson("fine-one").save()
        make_lesson("fine-two", order=2).save()

        self.assertIn("All 2 lesson slugs are valid", self.run_command())

    def test_lists_each_invalid_row_with_its_reason(self):
        make_lesson("fine-one").save()
        make_lesson("Bad Slug", order=2).save()
        make_lesson("trailing-", order=3).save()

        output = self.run_command()

        self.assertIn("Bad Slug", output)
        self.assertIn("trailing-", output)
        self.assertIn("uppercase", output)
        self.assertIn("ends with a hyphen", output)
        self.assertNotIn("fine-one", output)

    def test_json_output_has_ids_slugs_and_problems(self):
        good = make_lesson("fine-one")
        good.save()
        bad = make_lesson("Bad Slug", order=2)
        bad.save()

        payload = json.loads(self.run_command("--format", "json"))

        self.assertEqual(payload["checked"], 2)
        self.assertTrue(payload["has_invalid"])
        self.assertEqual(
            payload["invalid"],
            [{"id": bad.id, "slug": "Bad Slug", "problems": ["uppercase", "space"]}],
        )

    def test_exits_cleanly_by_default_even_with_invalid_rows(self):
        make_lesson("Bad Slug").save()

        self.assertIn("1 of 1", self.run_command())

    def test_fail_on_invalid_raises_a_command_error(self):
        make_lesson("Bad Slug").save()

        with self.assertRaises(CommandError):
            self.run_command("--fail-on-invalid")

    def test_fail_on_invalid_passes_when_all_are_valid(self):
        make_lesson("fine-one").save()

        self.run_command("--fail-on-invalid")

    def test_an_empty_table_is_fine(self):
        self.assertIn("All 0 lesson slugs are valid", self.run_command())
