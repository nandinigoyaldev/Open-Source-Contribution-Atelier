import json
from typing import Any, Dict, List, Tuple

REQUIRED_APP_PATHS: Dict[str, Dict[str, Any]] = {
    "/api/accessibility/preferences/": {
        "tags": ["accessibility"],
        "get": {
            "summary": "Get user accessibility preferences",
            "responses": {"200": {"description": "Current preferences"}},
        },
        "patch": {
            "summary": "Update user accessibility preferences",
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": {"type": "object"}}},
            },
            "responses": {"200": {"description": "Updated preferences"}},
        },
    },
    "/api/gamification/streak-freeze/": {
        "tags": ["gamification"],
        "get": {
            "summary": "Get remaining streak freezes",
            "responses": {"200": {"description": "Remaining freeze count"}},
        },
    },
    "/api/onboarding/checklist/": {
        "tags": ["onboarding"],
        "get": {
            "summary": "Get onboarding checklist state",
            "responses": {"200": {"description": "Checklist steps and visibility"}},
        },
        "post": {
            "summary": "Complete or dismiss checklist step",
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": {"type": "object"}}},
            },
            "responses": {"200": {"description": "Updated checklist state"}},
        },
    },
    "/api/organizations/quota/": {
        "tags": ["organizations"],
        "get": {
            "summary": "Get organization API quota usage",
            "responses": {
                "200": {"description": "Quota limit, remaining, and reset window"}
            },
        },
    },
    "/api/feature-flags/{flag_key}/history/": {
        "tags": ["feature_flags"],
        "get": {
            "summary": "Get audit history for a feature flag",
            "responses": {"200": {"description": "List of audit entries"}},
        },
    },
    "/api/moderation/notes/queue/": {
        "tags": ["moderation"],
        "get": {
            "summary": "List pending notes for moderation",
            "responses": {"200": {"description": "Paginated moderation queue"}},
        },
        "post": {
            "summary": "Approve or reject a pending note",
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": {"type": "object"}}},
            },
            "responses": {"200": {"description": "Decision recorded"}},
        },
    },
    "/api/uploads/signed-url/": {
        "tags": ["uploads"],
        "post": {
            "summary": "Issue a short-TTL signed upload URL",
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": {"type": "object"}}},
            },
            "responses": {"200": {"description": "Signed URL and expiry timestamp"}},
        },
    },
    "/api/health/workers/": {
        "tags": ["health"],
        "get": {
            "summary": "Check Celery worker heartbeat liveness",
            "responses": {"200": {"description": "Worker status and last-seen age"}},
        },
    },
}


def build_openapi_document(
    base_schema: Dict[str, Any] | None = None,
) -> Tuple[Dict[str, Any], List[str]]:
    """
    Merge newer app endpoint schemas into the OpenAPI document.
    Returns (schema_dict, warnings_list).
    """
    warnings: List[str] = []
    schema: Dict[str, Any] = (
        dict(base_schema)
        if base_schema
        else {
            "openapi": "3.0.3",
            "info": {
                "title": "Open Source Contribution Atelier API",
                "version": "1.0.0",
            },
            "paths": {},
        }
    )
    paths = dict(schema.get("paths", {}))
    for path, definition in REQUIRED_APP_PATHS.items():
        paths[path] = definition
    schema["paths"] = dict(sorted(paths.items()))
    return schema, warnings


def is_schema_stale(committed_json: str, generated_schema: Dict[str, Any]) -> bool:
    """Return True if the committed OpenAPI JSON differs from the generated schema."""
    try:
        committed = json.loads(committed_json)
    except json.JSONDecodeError:
        return True
    return committed != generated_schema
