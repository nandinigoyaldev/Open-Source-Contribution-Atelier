"""
Gateway-level tests for depth, complexity and introspection handling.
"""

from typing import Any
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient, APITestCase

from apps.graphql_gateway import gateway


class GraphQLDepthComplexityGatewayTest(APITestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(
            username="depth", password="password123"
        )
        self.api = APIClient()
        self.api.force_authenticate(user=user)
        self.url = reverse("graphql_gateway:graphql_gateway")
        gateway._graphql_router = None
        patcher = patch("apps.graphql_gateway.gateway.requests.post")
        self.upstream = patcher.start()
        self.addCleanup(patcher.stop)
        self.upstream.return_value.json.return_value = {"data": {"modules": []}}

    def run_query(self, query) -> Any:
        return self.api.post(self.url, {"query": query}, format="json")

    def test_query_at_the_depth_limit_is_forwarded(self):
        query = "query { modules { a { b { c { d { e { f { g { h } } } } } } } } }"

        response = self.run_query(query)

        self.assertFalse(response.json().get("errors"))
        self.assertTrue(self.upstream.called)

    def test_query_one_level_over_the_limit_is_rejected_with_a_stable_code(self):
        query = (
            "query { modules { a { b { c { d { e { f { g { h { i } } } } } } } } } }"
        )

        response = self.run_query(query)

        self.assertEqual(response.status_code, 200)
        error = response.json()["errors"][0]
        self.assertEqual(error["extensions"], {"code": "QUERY_TOO_DEEP", "limit": 10})
        self.assertEqual(error["message"], "Query depth exceeds limit of 10")
        self.upstream.assert_not_called()

    def test_alias_flood_is_rejected_before_execution(self):
        aliases = " ".join(f"m{i}: modules(limit: 100) {{ id }}" for i in range(11))

        response = self.run_query(f"query {{ {aliases} }}")

        error = response.json()["errors"][0]
        self.assertEqual(error["extensions"]["code"], "QUERY_TOO_COMPLEX")
        self.upstream.assert_not_called()

    @override_settings(GRAPHQL_MAX_COMPLEXITY=41)
    def test_complexity_boundary_at_limit_and_limit_plus_one(self):
        self.assertFalse(
            self.run_query("query { modules(limit: 20) { id title } }")
            .json()
            .get("errors")
        )
        self.upstream.reset_mock()

        response = self.run_query("query { modules(limit: 21) { id title } }")

        self.assertEqual(
            response.json()["errors"][0]["extensions"]["code"], "QUERY_TOO_COMPLEX"
        )
        self.upstream.assert_not_called()

    def test_error_body_has_no_stack_trace(self):
        response = self.run_query(
            "query { modules { a { b { c { d { e { f { g { h { i } } } } } } } } } }"
        )

        body = response.content.decode()
        self.assertNotIn("Traceback", body)
        self.assertEqual(set(response.json()["errors"][0]), {"message", "extensions"})

    def test_rejected_query_is_logged_without_its_text(self):
        query = "query { modules { a { b { c { d { e { f { g { h { secret } } } } } } } } } }"

        with self.assertLogs("apps.graphql_gateway.limits", level="WARNING") as logs:
            self.run_query(query)

        self.assertIn("code=QUERY_TOO_DEEP", logs.output[0])
        self.assertNotIn("secret", logs.output[0])

    def test_introspection_is_not_rejected_by_the_limits(self):
        query = (
            "query { __schema { types { fields { type { ofType { ofType { ofType "
            "{ ofType { ofType { name } } } } } } } } } }"
        )

        response = self.run_query(query)

        for error in response.json().get("errors", []):
            self.assertNotIn("code", error.get("extensions", {}))
        self.assertTrue(self.upstream.called)  # it passed the limits

    @override_settings(GRAPHQL_MAX_INTROSPECTION_DEPTH=3)
    def test_runaway_introspection_is_rejected(self):
        response = self.run_query("query { __schema { types { fields { name } } } }")

        error = response.json()["errors"][0]
        self.assertEqual(error["extensions"], {"code": "QUERY_TOO_DEEP", "limit": 3})
