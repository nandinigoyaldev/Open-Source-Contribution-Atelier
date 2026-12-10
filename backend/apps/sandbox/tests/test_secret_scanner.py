"""
Tests for the sandbox secret scanner (#3551).

Every credential here is synthetic and built at runtime from parts (a stride
through an alphabet, or one repeated character), so that no realistic token is
written in the source.
"""

import hashlib
import time
import uuid

import pytest

from apps.sandbox.services.secret_scanner import (
    ALLOWLIST_PRAGMA,
    RULES,
    SecretScanner,
    educational_warning,
    parse_added_lines,
    redact_secrets,
    shannon_entropy,
)

UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
LOWER = "abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"
ALNUM = UPPER + LOWER + DIGITS
HEX = "0123456789abcdef"
B64 = ALNUM + "+/"


def fake(n, alphabet=ALNUM, step=7, start=3):
    """An obviously synthetic, high-entropy string: a stride through the alphabet."""
    return "".join(alphabet[(start + i * step) % len(alphabet)] for i in range(n))


def pem(label):
    body = "\n".join(fake(64, B64, step=5, start=i) for i in range(4))
    dashes = "-" * 5
    return f"{dashes}BEGIN {label}{dashes}\n{body}\n{dashes}END {label}{dashes}"


def synthetic_secrets():
    """rule id -> a snippet of code or config that contains one such secret."""
    up_digits = UPPER + DIGITS
    return {
        "rsa-private-key": pem("RSA PRIVATE KEY"),
        "openssh-private-key": pem("OPENSSH PRIVATE KEY"),
        "ec-private-key": pem("EC PRIVATE KEY"),
        "dsa-private-key": pem("DSA PRIVATE KEY"),
        "pkcs8-private-key": pem("PRIVATE KEY"),
        "encrypted-private-key": pem("ENCRYPTED PRIVATE KEY"),
        "pgp-private-key": pem("PGP PRIVATE KEY BLOCK"),
        "putty-private-key": "PuTTY-User-Key-File-"  # pragma: allowlist secret
        + "3: ssh-ed25519",
        "aws-access-key-id": "aws_access_key_id = " + "AKIA" + fake(16, up_digits),
        "aws-secret-access-key": 'aws_secret_access_key = "' + fake(40, B64) + '"',
        "google-api-key": 'const key = "' + "AIza" + fake(35) + '";',
        "google-oauth-client-secret": '"client_secret": "' + "GOCSPX-" + fake(28) + '"',
        "gcp-service-account-key": '"private_key_id": "' + fake(40, HEX) + '",',
        "azure-storage-account-key": "DefaultEndpointsProtocol=https;AccountName=demo;"
        + "AccountKey="
        + fake(86, ALNUM + "+/")
        + "==",
        "digitalocean-token": "DO_TOKEN = " + "dop_v1_" + fake(64, HEX),
        "heroku-api-key": "HEROKU_API_KEY: "
        + "-".join(fake(n, HEX, start=n) for n in (8, 4, 4, 4, 12)),
        "hashicorp-vault-token": "VAULT_TOKEN=" + "hvs." + fake(95),
        "doppler-token": "DOPPLER_TOKEN=" + "dp.pt." + fake(43),
        "supabase-token": "token: " + "sbp_" + fake(40, HEX),
        "github-pat": "token = " + "ghp_" + "A" * 36,
        "github-oauth-token": "gho_" + fake(36),
        "github-user-to-server-token": "ghu_" + fake(36),
        "github-server-to-server-token": "ghs_" + fake(36),
        "github-refresh-token": "ghr_" + fake(76),
        "github-fine-grained-pat": "github_pat_" + fake(22) + "_" + fake(59, start=9),
        "gitlab-pat": "glpat-" + fake(20),
        "npm-token": "//registry.npmjs.org/:_authToken=" + "npm_" + fake(36),
        "pypi-token": "password = " + "pypi-AgEIcHlwaS5vcmc" + fake(60),
        "atlassian-api-token": "JIRA=" + "ATATT3" + fake(186),
        "postman-api-key": "PMAK-" + fake(24, HEX) + "-" + fake(34, HEX, start=5),
        "linear-api-key": "lin_api_" + fake(40),
        "grafana-service-account-token": "glsa_" + fake(32) + "_" + fake(8, HEX),
        "new-relic-user-key": "NRAK-" + fake(27, up_digits),
        "openai-api-key": "sk-" + fake(20) + "T3BlbkFJ" + fake(20, start=11),
        "openai-project-key": 'OPENAI_API_KEY="' + "sk-proj-" + fake(120) + '"',
        "anthropic-api-key": "sk-ant-" + "api03-" + fake(93) + "AA",
        "huggingface-token": "hf_" + fake(34),
        "replicate-token": "r8_" + fake(37),
        "stripe-secret-key": "stripe.api_key = '" + "sk_live_" + fake(24) + "'",
        "stripe-webhook-secret": "whsec_" + fake(32),
        "square-access-token": "sq0atp-" + fake(22),
        "square-oauth-secret": "sq0csp-" + fake(43),
        "shopify-token": "shpat_" + fake(32, HEX),
        "twilio-api-key": "TWILIO_KEY = " + "SK" + fake(32, HEX),
        "sendgrid-api-key": "SG." + fake(22) + "." + fake(43, start=17),
        "mailgun-api-key": "key-" + fake(32, HEX),
        "mailchimp-api-key": fake(32, HEX) + "-us" + "14",
        "slack-bot-token": "xoxb-"
        + fake(12, DIGITS)
        + "-"
        + fake(13, DIGITS, start=1)
        + "-"
        + fake(24),
        "slack-user-token": "xoxp-"
        + "-".join(fake(12, DIGITS, start=n) for n in range(3))
        + "-"
        + fake(32),
        "slack-app-token": "xapp-1-"
        + fake(11, up_digits)
        + "-"
        + fake(13, DIGITS)
        + "-"
        + fake(64, HEX),
        "slack-webhook-url": "https://hooks.slack.com/services/"
        + "T"
        + fake(9, up_digits)
        + "/B"
        + fake(10, up_digits)
        + "/"
        + fake(24),
        "discord-webhook-url": "https://discord.com/api/webhooks/"
        + fake(18, DIGITS)
        + "/"
        + fake(68),
        "discord-bot-token": "DISCORD_BOT = 'M"
        + fake(23)
        + "."
        + fake(6)
        + "."
        + fake(27)
        + "'",
        "telegram-bot-token": "bot = " + fake(9, DIGITS) + ":AA" + fake(33),
        "facebook-access-token": "EAACEdEose0cBA" + fake(30),
        "firebase-cloud-messaging-key": "AAAA" + fake(7) + ":" + fake(140),
        "json-web-token": "Authorization: Bearer "
        + "eyJ"
        + fake(20)
        + "."
        + "eyJ"
        + fake(30)
        + "."
        + fake(43),
        "credentials-in-url": 'DATABASE_URL = "postgres://app:'
        + fake(18)
        + '@db.internal:5432/app"',
        "generic-secret": 'SECRET_KEY = "django-insecure-' + fake(40) + '"',
        "generic-secret-env": "export SERVICE_PASSWORD=" + fake(24),
    }


GITHUB_TOKEN = "ghp_" + "A" * 36
SPECIFIC_RULES = [rule for rule in RULES if not rule.generic]


@pytest.fixture(scope="module")
def scanner():
    return SecretScanner()


# --- Detection -------------------------------------------------------------


def test_catalogue_covers_more_than_40_credential_formats():
    assert len(SPECIFIC_RULES) >= 40
    assert len({rule.id for rule in RULES}) == len(RULES)


def test_every_rule_has_a_synthetic_sample():
    assert set(synthetic_secrets()) == {rule.id for rule in RULES}


@pytest.mark.parametrize("rule_id", sorted(synthetic_secrets()))
def test_detects_each_listed_format(scanner, rule_id):
    snippet = synthetic_secrets()[rule_id]
    findings = scanner.scan_text(snippet, path="config.py")

    assert rule_id in [finding.rule_id for finding in findings]


def test_detection_rate_is_100_percent(scanner):
    samples = synthetic_secrets()
    detected = [
        rule_id
        for rule_id, snippet in samples.items()
        if any(f.rule_id == rule_id for f in scanner.scan_text(snippet))
    ]
    assert len(detected) / len(samples) == 1.0


def test_one_finding_per_secret(scanner):
    # A specific rule and the generic one must not both report the same line.
    findings = scanner.scan_text('API_TOKEN = "' + GITHUB_TOKEN + '"')
    assert [f.rule_id for f in findings] == ["github-pat"]


def test_findings_never_contain_the_secret(scanner):
    for snippet in synthetic_secrets().values():
        values = scanner.secret_values(snippet)
        assert values
        for finding in scanner.scan_text(snippet):
            assert len(finding.preview.split("…")[0]) <= 4
            body = str(finding.as_dict())
            assert not any(value in body for value in values)


def test_generic_rule_needs_a_random_value(scanner):
    random_value = fake(24)
    assert shannon_entropy(random_value) > 3.5
    assert scanner.scan_text(f'api_key = "{random_value}"')
    assert not scanner.scan_text('password = "password123"')
    assert not scanner.scan_text('token = "aaaaaaaaaaaaaaaa"')
    assert not scanner.scan_text('api_key = "{api_key_from_vault}"')
    assert not scanner.scan_text("url = f'https://me:{token}@github.com/me/r.git'")


def test_allowlist_pragma_silences_one_line(scanner):
    text = (
        f'TOKEN = "{GITHUB_TOKEN}"  # {ALLOWLIST_PRAGMA}\n'
        f'OTHER = "{GITHUB_TOKEN}"\n'
    )
    findings = scanner.scan_text(text)
    assert [(f.rule_id, f.line) for f in findings] == [("github-pat", 2)]


# --- Sensitive file names --------------------------------------------------


@pytest.mark.parametrize(
    "path, rule_id",
    [
        (".env", "env-file"),
        ("backend/.env.local", "env-file"),
        (".env.production", "env-file"),
        ("home/.ssh/id_rsa", "private-key-file"),
        ("certs/server.p12", "private-key-file"),
        (".aws/credentials", "credentials-file"),
        (".netrc", "credentials-file"),
    ],
)
def test_flags_files_that_should_never_be_committed(scanner, path, rule_id):
    report = scanner.scan_files({path: "DEBUG=true\n"})
    assert [f.rule_id for f in report.findings] == [rule_id]
    assert report.findings[0].line == 0


@pytest.mark.parametrize(
    "path", [".env.example", ".env.sample", ".env.template", "id_rsa.pub", "env.py"]
)
def test_template_and_public_files_are_fine(scanner, path):
    assert not scanner.scan_files({path: "API_KEY=your-api-key-here\n"}).blocked


def test_empty_env_file_is_fine(scanner):
    assert not scanner.scan_files({".env": "\n"}).blocked


# --- Diffs -----------------------------------------------------------------


def _diff():
    return (
        "diff --git a/app.py b/app.py\n"
        "index 1111111..2222222 100644\n"
        "--- a/app.py\n"
        "+++ b/app.py\n"
        "@@ -10,3 +10,4 @@ import os\n"
        " def main():\n"
        '-    token = os.environ["GITHUB_TOKEN"]\n'
        f'+    token = "{GITHUB_TOKEN}"\n'
        "+    retries = 3\n"
        "     return token\n"
        "diff --git a/old.py b/old.py\n"
        "deleted file mode 100644\n"
        "--- a/old.py\n"
        "+++ /dev/null\n"
        "@@ -1 +0,0 @@\n"
        f'-KEY = "{GITHUB_TOKEN}"\n'
        "diff --git a/.env b/.env\n"
        "new file mode 100644\n"
        "--- /dev/null\n"
        "+++ b/.env\n"
        "@@ -0,0 +1,2 @@\n"
        "+DEBUG=true\n"
        f"+GITHUB_TOKEN={GITHUB_TOKEN}\n"
    )


def test_diff_reports_added_lines_with_new_line_numbers(scanner):
    report = scanner.scan_diff(_diff())

    assert report.blocked
    assert [(f.rule_id, f.path, f.line) for f in report.findings] == [
        ("github-pat", "app.py", 11),
        ("env-file", ".env", 0),
        ("github-pat", ".env", 2),
    ]


def test_removed_and_context_lines_are_not_reported(scanner):
    diff = (
        "--- a/settings.py\n"
        "+++ b/settings.py\n"
        "@@ -1,2 +1,2 @@\n"
        f' OLD = "{GITHUB_TOKEN}"\n'
        f'-NEW = "{GITHUB_TOKEN}"\n'
        '+NEW = os.environ["TOKEN"]\n'
    )
    assert not scanner.scan_diff(diff).blocked


def test_parse_added_lines_skips_deleted_files():
    files, structured = parse_added_lines(_diff())
    assert structured
    assert [f.path for f in files] == ["app.py", ".env"]


def test_text_without_diff_structure_is_scanned_whole(scanner):
    report = scanner.scan_diff(f"just a note with {GITHUB_TOKEN} in it")
    assert [f.rule_id for f in report.findings] == ["github-pat"]


# --- False positives -------------------------------------------------------


def _hashes_and_ids():
    names = [f"atelier-{n}" for n in range(5)]
    uuids = [str(uuid.uuid5(uuid.NAMESPACE_DNS, name)) for name in names]
    digests = [
        hashlib.new(algorithm, name.encode()).hexdigest()
        for algorithm in ("md5", "sha1", "sha256", "sha512")
        for name in names
    ]
    return uuids, digests


def clean_files():
    uuids, digests = _hashes_and_ids()
    sha256 = hashlib.sha256(b"").hexdigest()
    sha1 = hashlib.sha1(b"hello").hexdigest()
    return {
        "app/views.py": (
            "import os\n"
            "from django.conf import settings\n\n"
            'SECRET_KEY = os.environ["SECRET_KEY"]\n'
            'TOKEN_URL = "https://oauth2.googleapis.com/token"\n'
            "PASSWORD_MIN_LENGTH = 12\n\n"
            "def login(request):\n"
            '    password = request.data.get("password")\n'
            "    token = Token.objects.create(user=request.user)\n"
            '    if token.key != request.headers.get("X-Token"):\n'
            '        raise PermissionDenied("bad token")\n'
            "    client = OpenAI(\n"
            "        api_key=settings.OPENAI_API_KEY,\n"
            "    )\n"
            '    return {"token": token.key, "token_type": "Bearer"}\n\n'
            "def make_user(db):\n"
            '    return User.objects.create_user(username="alice", '
            'password="strongpass123")\n'
        ),
        "app/ids.py": "\n".join(
            [f'REQUEST_ID_{n} = "{value}"' for n, value in enumerate(uuids)]
            + [f'fixture = {{"id": "{uuids[0]}", "session_token_id": "{uuids[1]}"}}']
        ),
        "app/hashes.py": "\n".join(
            [f'DIGEST_{n} = "{value}"' for n, value in enumerate(digests)]
            + [
                f'checksum = "{sha1}"',
                f'token_hash = "{sha256}"',
                f'password_hash = "pbkdf2_sha256$600000${sha1[:22]}${sha256[:43]}"',
                f'commit = "{sha1}"  # git rev-parse HEAD',
            ]
        ),
        "requirements.txt": f"django==5.0.6 --hash=sha256:{sha256}\n",
        "src/api.ts": (
            "const apiKey = process.env.API_KEY;\n"
            "export const headers = { Authorization: `Bearer ${token}` };\n"
            'const secretName = "stripe-webhook";\n'
            'const tokenStorageKey = "atelier.access_token";\n'
        ),
        ".env.example": (
            "OPENAI_API_KEY=your-api-key-here\n"
            "DATABASE_URL=postgres://postgres:postgres@localhost:5432/atelier\n"
            "SECRET_KEY=change-me-in-production\n"
            "GITHUB_TOKEN=\n"
        ),
        "README.md": (
            'Set `API_KEY="<your key>"` and `password: "changeme"`.\n'
            "AWS documents the key " + "AKIA" + "IOSFODNN7" + "EXAMPLE.\n"
            "Connect with mysql://root:root@127.0.0.1/app or "
            "redis://:${REDIS_PASSWORD}@cache:6379.\n"
            f"Commit {sha1[:7]} fixed the task runner; ask for a risk review.\n"
        ),
        "config/settings.yml": (
            "auth:\n  token_ttl: 3600\n  secret_store: vault\n"
            "  password_policy: strict\n"
        ),
    }


@pytest.mark.parametrize("path", sorted(clean_files()))
def test_ordinary_code_is_not_flagged(scanner, path):
    report = scanner.scan_files({path: clean_files()[path]})
    assert report.findings == []


def test_uuids_and_hashes_are_not_flagged(scanner):
    uuids, digests = _hashes_and_ids()
    for value in uuids + digests:
        assert scanner.scan_text(value) == []
        assert scanner.scan_text(f"id: {value}") == []


# --- Output ----------------------------------------------------------------


def test_warning_explains_why_and_what_to_do(scanner):
    report = scanner.scan_files({".env": f"GITHUB_TOKEN={GITHUB_TOKEN}\n"})
    warning = report.warning

    assert warning == educational_warning(report.findings)
    for expected in (".gitignore", "history", "rotate", "git filter-repo"):
        assert expected in warning
    assert GITHUB_TOKEN not in warning
    assert educational_warning([]) == ""


def test_report_as_dict_is_safe_to_return(scanner):
    report = scanner.scan_files({"app.py": f'TOKEN = "{GITHUB_TOKEN}"'})
    body = report.as_dict()

    assert body["blocked"] is True
    assert body["findings"][0]["rule"] == "github-pat"
    assert GITHUB_TOKEN not in str(body)


def test_redact_secrets_in_a_command():
    command = f"git remote add origin https://me:{GITHUB_TOKEN}@github.com/me/repo.git"
    redacted = redact_secrets(command)

    assert GITHUB_TOKEN not in redacted
    assert redacted.startswith("git remote add origin https://me:[REDACTED]@")


def test_input_over_the_cap_is_marked_truncated():
    report = SecretScanner(max_chars=100).scan_files({"a.txt": "x = 1\n" * 50})
    assert report.truncated


def test_pathological_input_stays_fast(scanner):
    # Bounded patterns: no catastrophic backtracking on long identifier runs.
    started = time.perf_counter()
    scanner.scan_text("token " + "a." * 50_000)
    scanner.scan_text("password=" + "a" * 100_000)
    assert time.perf_counter() - started < 2.0


def test_scanning_a_commit_takes_less_than_20_ms(scanner):
    added = "\n".join(
        f"+    value_{n} = compute(item_{n}, token=request.user.pk)  # step {n}"
        for n in range(300)
    )
    diff = (
        "diff --git a/big.py b/big.py\n--- a/big.py\n+++ b/big.py\n"
        "@@ -1,0 +1,301 @@\n" + added + f'\n+API = "{GITHUB_TOKEN}"\n'
    )
    report = scanner.scan_diff(diff)  # warm-up
    # Best of three single scans, so one slow scheduler tick does not fail it.
    timings = []
    for _ in range(3):
        started = time.perf_counter()
        report = scanner.scan_diff(diff)
        timings.append((time.perf_counter() - started) * 1000)

    assert [f.rule_id for f in report.findings] == ["github-pat"]
    assert min(timings) < 20
