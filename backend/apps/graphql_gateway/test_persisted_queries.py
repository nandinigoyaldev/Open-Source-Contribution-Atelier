"""
Tests for persisted query allowlisting on the GraphQL gateway.
"""

import json
import tempfile
from io import StringIO
from pathlib import Path
from typing import Any
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient, APITestCase

from apps.graphql_gateway import gateway
from apps.graphql_gateway.persisted_queries import (
    build_manifest,
    hash_query,
    load_allowlist,
)

QUERY = "query { modules { id } }"
OTHER = "query { lessons { id } }"


class PersistedQueryGatewayTest(APITestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username="pq", password="x")
        self.api: Any = APIClient()
        self.api.force_authenticate(user=user)
        self.url = reverse("graphql_gateway:graphql_gateway")
        gateway._graphql_router = None
        patcher = patch("apps.graphql_gateway.gateway.requests.post")
        self.upstream = patcher.start()
        self.addCleanup(patcher.stop)
        self.upstream.return_value.json.return_value = {"data": {"modules": []}}

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.manifest = Path(tmp.name) / "pq.json"
        self.manifest.write_text(json.dumps(build_manifest({"a": QUERY})))
        override = override_settings(
            GRAPHQL_PERSISTED_QUERIES_FILE=str(self.manifest),
            GRAPHQL_ALLOW_RAW_QUERIES=False,
        )
        override.enable()
        self.addCleanup(override.disable)

    def test_allowlisted_id_executes(self):
        response = self.api.post(self.url, {"id": hash_query(QUERY)}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"], {"modules": []})
        self.upstream.assert_called_once()

    def test_apollo_style_extension_executes(self):
        body = {"extensions": {"persistedQuery": {"sha256Hash": hash_query(QUERY)}}}
        response = self.api.post(self.url, body, format="json")
        self.assertEqual(response.status_code, 200)
        self.upstream.assert_called_once()

    def test_get_request_with_id(self):
        response = self.api.get(self.url, {"id": hash_query(QUERY)})
        self.assertEqual(response.status_code, 200)

    def test_unknown_id_is_rejected_without_executing(self):
        response = self.api.post(self.url, {"id": hash_query(OTHER)}, format="json")
        self.assertEqual(response.status_code, 400)
        error = response.json()["errors"][0]
        self.assertEqual(error["extensions"]["code"], "PERSISTED_QUERY_NOT_FOUND")
        self.upstream.assert_not_called()

    def test_malformed_id_is_rejected(self):
        for bad in ("nope", "../../etc/passwd", 123, ["x"]):
            response = self.api.post(self.url, {"id": bad}, format="json")
            self.assertEqual(response.status_code, 400)
            self.assertEqual(
                response.json()["errors"][0]["extensions"]["code"],
                "PERSISTED_QUERY_NOT_FOUND",
            )
        self.upstream.assert_not_called()

    def test_raw_query_refused_by_default(self):
        response = self.api.post(self.url, {"query": QUERY}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["errors"][0]["extensions"]["code"],
            "PERSISTED_QUERY_REQUIRED",
        )
        self.upstream.assert_not_called()

    def test_raw_query_accepted_behind_dev_flag(self):
        with override_settings(GRAPHQL_ALLOW_RAW_QUERIES=True):
            response = self.api.post(self.url, {"query": QUERY}, format="json")
        self.assertEqual(response.status_code, 200)
        self.upstream.assert_called_once()

    def test_id_wins_over_raw_query_sent_alongside(self):
        body = {"id": hash_query(QUERY), "query": "query { me { secret } }"}
        self.api.post(self.url, body, format="json")
        sent = self.upstream.call_args.kwargs["json"]["query"]
        self.assertEqual(sent, QUERY)

    def test_unknown_id_is_not_rescued_by_dev_flag(self):
        with override_settings(GRAPHQL_ALLOW_RAW_QUERIES=True):
            body = {"id": hash_query(OTHER), "query": QUERY}
            response = self.api.post(self.url, body, format="json")
        self.assertEqual(response.status_code, 400)
        self.upstream.assert_not_called()

    def test_empty_request_is_a_400(self):
        response = self.api.post(self.url, {}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_missing_manifest_fails_closed(self):
        with override_settings(GRAPHQL_PERSISTED_QUERIES_FILE="/no/such/file.json"):
            response = self.api.post(self.url, {"id": hash_query(QUERY)}, format="json")
        self.assertEqual(response.status_code, 400)
        self.upstream.assert_not_called()

    def test_unknown_id_log_never_contains_query_text(self):
        with self.assertLogs("apps.graphql_gateway.persisted_queries", "WARNING") as cm:
            self.api.post(
                self.url,
                {"id": hash_query(OTHER), "query": "query { secretField }"},
                format="json",
            )
        self.assertNotIn("secretField", "\n".join(cm.output))


class AllowlistLoadingTest(SimpleTestCase):
    def test_tampered_entry_is_dropped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pq.json"
            path.write_text(json.dumps({hash_query(QUERY): OTHER}))
            with override_settings(GRAPHQL_PERSISTED_QUERIES_FILE=str(path)):
                self.assertEqual(load_allowlist(), {})

    def test_invalid_json_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pq.json"
            path.write_text("{not json")
            with override_settings(GRAPHQL_PERSISTED_QUERIES_FILE=str(path)):
                self.assertEqual(load_allowlist(), {})

    def test_raw_flag_defaults_to_debug(self):
        from apps.graphql_gateway.persisted_queries import raw_queries_allowed

        with override_settings(DEBUG=False, GRAPHQL_ALLOW_RAW_QUERIES=False):
            self.assertFalse(raw_queries_allowed())


class ManagementCommandTest(SimpleTestCase):
    def test_builds_manifest_from_graphql_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "docs"
            src.mkdir()
            (src / "a.graphql").write_text(QUERY + "\n")
            (src / "b.graphql").write_text(OTHER)
            out = Path(tmp) / "out.json"
            stdout = StringIO()
            call_command(
                "graphql_persisted_queries", str(src), output=str(out), stdout=stdout
            )
            data = json.loads(out.read_text())
            self.assertEqual(data, {hash_query(QUERY): QUERY, hash_query(OTHER): OTHER})
            self.assertIn("Wrote 2", stdout.getvalue())

    def test_empty_directory_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(CommandError):
                call_command("graphql_persisted_queries", tmp)
