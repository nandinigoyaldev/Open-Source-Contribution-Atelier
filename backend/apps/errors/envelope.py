import uuid
from typing import Any, Dict, List, Optional

STATUS_CODE_MAP: Dict[int, str] = {
    400: "VALIDATION_ERROR",
    401: "AUTHENTICATION_FAILED",
    403: "PERMISSION_DENIED",
    404: "NOT_FOUND",
    500: "INTERNAL_SERVER_ERROR",
}


def _normalize_field_errors(detail: Any) -> Dict[str, List[str]]:
    """Normalize DRF ValidationError dicts/lists into {field: [messages]}."""
    if isinstance(detail, dict):
        normalized: Dict[str, List[str]] = {}
        for field, value in detail.items():
            if isinstance(value, list):
                normalized[str(field)] = [str(v) for v in value]
            else:
                normalized[str(field)] = [str(value)]
        return normalized
    if isinstance(detail, list):
        return {"non_field_errors": [str(v) for v in detail]}
    return {}


def build_error_envelope(
    status_code: int,
    message: str,
    *,
    code: Optional[str] = None,
    field_errors: Optional[Dict[str, List[str]]] = None,
    request_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Return the unified API error envelope."""
    return {
        "error": {
            "code": code or STATUS_CODE_MAP.get(status_code, "API_ERROR"),
            "message": message,
            "field_errors": field_errors if field_errors is not None else {},
            "request_id": request_id or str(uuid.uuid4()),
        }
    }


def normalize_drf_error(
    status_code: int,
    data: Any,
    *,
    request_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Normalize strings, lists, DRF field dicts, or generic errors into the single envelope."""
    if isinstance(data, dict) and "error" in data and isinstance(data["error"], dict):
        err = data["error"]
        return build_error_envelope(
            status_code,
            str(err.get("message", "Request failed.")),
            code=err.get("code"),
            field_errors=err.get("field_errors", {}),
            request_id=request_id or err.get("request_id"),
        )

    if status_code == 400 and isinstance(data, (dict, list)):
        field_errors = _normalize_field_errors(data)
        message = "Validation failed."
        if isinstance(data, dict) and "detail" in data and len(data) == 1:
            message = str(data["detail"])
            field_errors = {}
        return build_error_envelope(
            400,
            message,
            field_errors=field_errors,
            request_id=request_id,
        )

    if isinstance(data, dict) and "detail" in data:
        return build_error_envelope(
            status_code, str(data["detail"]), request_id=request_id
        )
    if isinstance(data, list):
        return build_error_envelope(
            status_code,
            " ".join(str(x) for x in data),
            field_errors=_normalize_field_errors(data),
            request_id=request_id,
        )
    return build_error_envelope(
        status_code, str(data or "An unexpected error occurred."), request_id=request_id
    )


def custom_exception_handler(exc, context):
    """DRF custom exception handler returning the unified error envelope."""
    from rest_framework.response import Response
    from rest_framework.views import exception_handler

    request = context.get("request") if isinstance(context, dict) else None
    request_id = None
    if request is not None:
        request_id = getattr(request, "request_id", None) or request.headers.get(
            "X-Request-ID"
        )

    response = exception_handler(exc, context)
    if response is None:
        payload = build_error_envelope(
            500,
            "An internal server error occurred.",
            request_id=request_id,
        )
        return Response(payload, status=500)

    response.data = normalize_drf_error(
        response.status_code, response.data, request_id=request_id
    )
    return response
