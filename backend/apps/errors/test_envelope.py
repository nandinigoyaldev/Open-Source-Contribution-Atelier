from .envelope import build_error_envelope, normalize_drf_error


def _assert_contract(payload: dict, expected_code: str, expected_req_id: str):
    assert "error" in payload
    err = payload["error"]
    assert set(err.keys()) == {"code", "message", "field_errors", "request_id"}
    assert err["code"] == expected_code
    assert err["request_id"] == expected_req_id
    assert isinstance(err["message"], str) and err["message"]
    assert isinstance(err["field_errors"], dict)


def test_contract_400_validation_dict():
    raw = {"email": ["Enter a valid email address."], "password": "Too short."}
    payload = normalize_drf_error(400, raw, request_id="req-400")
    _assert_contract(payload, "VALIDATION_ERROR", "req-400")
    assert payload["error"]["field_errors"] == {
        "email": ["Enter a valid email address."],
        "password": ["Too short."],
    }


def test_contract_403_permission_denied():
    payload = normalize_drf_error(403, {"detail": "Forbidden"}, request_id="req-403")
    _assert_contract(payload, "PERMISSION_DENIED", "req-403")
    assert payload["error"]["message"] == "Forbidden"


def test_contract_404_not_found():
    payload = normalize_drf_error(404, {"detail": "Not found."}, request_id="req-404")
    _assert_contract(payload, "NOT_FOUND", "req-404")
    assert payload["error"]["message"] == "Not found."


def test_contract_500_internal_server_error():
    payload = build_error_envelope(
        500, "An internal server error occurred.", request_id="req-500"
    )
    _assert_contract(payload, "INTERNAL_SERVER_ERROR", "req-500")
