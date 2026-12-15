"""
Tests for the GraphQL gateway budgets.
"""

from typing import Any
from unittest.mock import patch

import requests
from django.contrib.auth import get_user_model
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient, APITestCase

from apps.graphql_gateway import gateway


@override_settings(GRAPHQL_ALLOW_RAW_QUERIES=True)
class GraphQLLimitsTest(APITestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(
            username="limits", password="password123"
        )
        self.api = APIClient()
        self.api.force_authenticate(user=user)
        self.url = reverse("graphql_gateway:graphql_gateway")
        gateway._graphql_router = None  # fresh circuit breakers
        patcher = patch("apps.graphql_gateway.gateway.requests.post")
        self.upstream = patcher.start()
        self.addCleanup(patcher.stop)
        self.upstream.return_value.json.return_value = {"data": {"modules": []}}

    def run_query(self, query, variables=None) -> Any:
        body = {"query": query}
        if variables is not None:
            body["variables"] = variables
        return self.api.post(self.url, body, format="json")

    def assert_rejected(self, response, code):
        error = response.json()["errors"][0]
        self.assertEqual(error["extensions"]["code"], code)
        self.upstream.assert_not_called()

    def test_nested_curriculum_and_progress_queries_still_run(self):
        query = """
        query Curriculum($count: Int) {
          modules(limit: $count) {
            id
            title
            lessons { id title exercises { id prompt } }
          }
          userProgress(userId: 1, moduleId: 2) {
            module { id lessons { id } }
          }
        }
        """
        response = self.run_query(query, {"count": 20})

        self.assertFalse(response.json().get("errors"))
        self.assertTrue(self.upstream.called)

    def test_depth_hidden_in_fragments_is_counted(self):
        query = """
        query { modules { ...One } }
        fragment One on Module { a { b { c { d { ...Two } } } } }
        fragment Two on Module { e { f { g { h { i } } } } }
        """
        self.assert_rejected(self.run_query(query), "QUERY_TOO_DEEP")

    @override_settings(GRAPHQL_MAX_DEPTH=3)
    def test_depth_limit_is_configurable(self):
        response = self.run_query("query { modules { lessons { id } } }")

        self.assert_rejected(response, "QUERY_TOO_DEEP")
        self.assertEqual(response.json()["errors"][0]["extensions"]["limit"], 3)

    def test_large_page_sizes_are_too_complex(self):
        query = "query { modules(limit: 1000) { lessons { id title } } }"

        self.assert_rejected(self.run_query(query), "QUERY_TOO_COMPLEX")

    def test_page_size_from_variables_and_defaults_is_counted(self):
        query = "query Q($n: Int = 5000) { modules(limit: $n) { id title } }"

        self.assert_rejected(self.run_query(query), "QUERY_TOO_COMPLEX")
        self.assert_rejected(self.run_query(query, {"n": 900}), "QUERY_TOO_COMPLEX")

    def test_repeated_fragments_are_costed_without_blowing_up(self):
        parts = [
            f"fragment F{i} on Module {{ ...F{i + 1} ...F{i + 1} }}" for i in range(60)
        ]
        parts.append("fragment F60 on Module { id }")
        query = "query { modules { ...F0 } } " + " ".join(parts)

        self.assert_rejected(self.run_query(query), "QUERY_TOO_COMPLEX")

    def test_fragment_cycle_is_rejected(self):
        query = """
        query { modules { ...A } }
        fragment A on Module { ...B }
        fragment B on Module { ...A }
        """
        self.assert_rejected(self.run_query(query), "FRAGMENT_CYCLE")

    @override_settings(GRAPHQL_MAX_QUERY_LENGTH=20)
    def test_long_query_is_rejected(self):
        response = self.run_query("query { modules { id title } }")

        self.assert_rejected(response, "QUERY_TOO_LONG")

    @override_settings(GRAPHQL_MAX_VARIABLES_BYTES=50)
    def test_large_variables_are_rejected(self):
        response = self.run_query("query { modules { id } }", {"text": "x" * 100})

        self.assert_rejected(response, "VARIABLES_TOO_LARGE")

    def test_variables_must_be_an_object(self):
        response = self.run_query("query { modules { id } }", [1, 2])

        self.assert_rejected(response, "BAD_VARIABLES")

    @override_settings(GRAPHQL_MAX_RESPONSE_BYTES=100)
    def test_oversized_response_is_withheld(self):
        self.upstream.return_value.json.return_value = {
            "data": {"modules": [{"title": "x" * 500}]}
        }

        response = self.run_query("query { modules { title } }")

        error = response.json()["errors"][0]
        self.assertEqual(error["extensions"]["code"], "RESPONSE_TOO_LARGE")
        self.assertNotIn("data", response.json())

    def test_upstream_errors_do_not_expose_internals(self):
        self.upstream.side_effect = requests.exceptions.ConnectionError(
            "http://internal-host:8001 refused"
        )

        response = self.run_query("query { modules { id } }")

        self.assertNotIn("internal-host", response.content.decode())

    def test_unexpected_errors_do_not_expose_internals(self):
        with patch(
            "apps.graphql_gateway.views.execute_graphql",
            side_effect=RuntimeError("secret detail"),
        ):
            response = self.run_query("query { modules { id } }")

        self.assertEqual(response.status_code, 500)
        self.assertNotIn("secret detail", response.content.decode())
