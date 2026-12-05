import json
import re
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from apps.webhooks.security import build_signature_headers, serialize_payload

GUIDE = Path(__file__).resolve().parents[4] / "docs" / "WEBHOOKS.md"


@pytest.mark.parametrize("case", ["valid", "tampered", "wrong_secret", "expired"])
def test_documented_verifiers_match_sender(settings, case):
    now = 1900000000
    secret = "test-secret"
    body = serialize_payload({"event": "lesson.completed", "text": "hello"})
    headers = build_signature_headers(secret, body, now=now)
    if case == "tampered":
        body += b" "
    if case == "wrong_secret":
        secret = "wrong-secret"
    if case == "expired":
        now += 301

    guide = GUIDE.read_text(encoding="utf-8")
    python_code = re.search(
        r"### Verification Example \(Python\):\s*```python\n(.*?)```", guide, re.S
    ).group(1)
    node_code = re.search(
        r"### Verification example \(Node.js\).*?```javascript\n(.*?)```", guide, re.S
    ).group(1)
    namespace = {}
    exec(python_code, namespace)
    with patch("time.time", return_value=now):
        actual_python = namespace["verify_webhook"](body, secret, headers)

    data = json.dumps(
        {
            "body": list(body),
            "secret": secret,
            "headers": {k.lower(): v for k, v in headers.items()},
            "now": now,
        }
    )
    runner = (
        node_code
        + "\nconst data = JSON.parse(process.argv[1]); console.log(verifyWebhook(Buffer.from(data.body), data.secret, data.headers, data.now));"
    )
    result = subprocess.run(
        ["node", "-e", runner, data], check=True, capture_output=True, text=True
    )
    assert actual_python is (case == "valid")
    assert result.stdout.strip() == str(case == "valid").lower()
