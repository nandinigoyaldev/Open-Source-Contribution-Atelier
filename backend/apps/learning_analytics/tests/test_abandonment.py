# The Django stubs do not know the test client's response type.
# pyright: reportAttributeAccessIssue=false
"""
Tests for lesson abandonment recording and aggregation.
"""

from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.learning_analytics.abandonment import record_step, summarize_lesson
from apps.learning_analytics.models import LessonStepReach

SLUG = "what-is-open-source"


def make_learners(count, step, prefix, completed=False, idle=True, step_count=4):
    for i in range(count):
        user = User.objects.create_user(username=f"{prefix}{i}")
        record_step(user, SLUG, step, step_count, completed)
        if idle:
            LessonStepReach.objects.filter(user=user).update(
                last_seen_at=timezone.now() - timedelta(hours=1)
            )


class SummarizeLessonTest(TestCase):
    def test_withholds_everything_for_a_small_lesson_group(self):
        make_learners(4, 1, "a")

        summary = summarize_lesson(SLUG)

        self.assertFalse(summary["enough_data"])
        self.assertIsNone(summary["learners"])
        self.assertEqual(summary["steps"], [])

    def test_counts_only_idle_unfinished_learners_and_hides_small_steps(self):
        make_learners(5, 1, "stopped")
        make_learners(2, 2, "few")
        make_learners(6, 3, "done", completed=True)
        make_learners(6, 0, "reading", idle=False)

        summary = summarize_lesson(SLUG)

        self.assertEqual(summary["learners"], 19)
        self.assertEqual(
            [(s["stopped"], s["hidden"]) for s in summary["steps"]],
            [(0, False), (5, False), (None, True), (0, False)],
        )


class RecordStepTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="learner")

    def test_keeps_the_furthest_step_and_completion(self):
        record_step(self.user, SLUG, 2, 4, completed=True)
        reach = record_step(self.user, SLUG, 0, 4)

        self.assertEqual(reach.furthest_step, 2)
        self.assertTrue(reach.completed)
        self.assertEqual(LessonStepReach.objects.count(), 1)

    def test_restarts_the_position_when_the_lesson_changes_shape(self):
        record_step(self.user, SLUG, 3, 4)
        reach = record_step(self.user, SLUG, 1, 6)

        self.assertEqual((reach.furthest_step, reach.step_count), (1, 6))


class LessonAbandonmentApiTest(TestCase):
    def setUp(self):
        self.learner = User.objects.create_user(username="learner")
        self.staff = User.objects.create_user(username="author", is_staff=True)
        self.client = APIClient()
        self.report_url = reverse("learning_analytics:lesson-reach")
        self.summary_url = reverse("learning_analytics:lesson-abandonment", args=[SLUG])

    def test_learner_can_report_a_step(self):
        self.client.force_authenticate(self.learner)

        response = self.client.post(
            self.report_url,
            {"lesson_slug": SLUG, "step": 1, "step_count": 4},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(LessonStepReach.objects.get().furthest_step, 1)

    def test_rejects_a_step_outside_the_lesson(self):
        self.client.force_authenticate(self.learner)

        response = self.client.post(
            self.report_url,
            {"lesson_slug": SLUG, "step": 4, "step_count": 4},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(LessonStepReach.objects.exists())

    def test_requires_sign_in_to_report(self):
        response = self.client.post(self.report_url, {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_only_staff_can_read_the_summary(self):
        self.client.force_authenticate(self.learner)
        self.assertEqual(
            self.client.get(self.summary_url).status_code, status.HTTP_403_FORBIDDEN
        )

        self.client.force_authenticate(self.staff)
        self.assertEqual(
            self.client.get(self.summary_url).status_code, status.HTTP_200_OK
        )
