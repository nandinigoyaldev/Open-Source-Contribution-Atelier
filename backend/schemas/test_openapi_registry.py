import json

from .openapi_registry import (
    REQUIRED_APP_PATHS,
    build_openapi_document,
    is_schema_stale,
)


def test_generated_schema_includes_newer_apps_without_warnings():
    schema, warnings = build_openapi_document()
    assert warnings == []
    for path in REQUIRED_APP_PATHS:
        assert path in schema["paths"]
        methods = schema["paths"][path]
        for method_name in ("get", "post", "patch"):
            if method_name in methods:
                assert "responses" in methods[method_name]


def test_is_schema_stale_detects_drift():
    schema, _ = build_openapi_document()
    fresh_json = json.dumps(schema, sort_keys=True)
    assert is_schema_stale(fresh_json, schema) is False

    stale_schema = dict(schema)
    stale_schema["paths"] = {}
    stale_json = json.dumps(stale_schema, sort_keys=True)
    assert is_schema_stale(stale_json, schema) is True

    assert is_schema_stale("{invalid json", schema) is True
