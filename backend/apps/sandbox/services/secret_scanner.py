"""
Secret scanning for the sandbox's simulated Git world (issue #3551).

Students sometimes commit ``.env`` files, cloud keys or SSH private keys into
their sandbox repositories. Once such a repository is exported or shared, the
credentials have leaked. ``SecretScanner`` looks for them in three places:

* commit diffs, only the lines a commit adds: the simulated pre-receive hook,
  ``POST /api/sandbox/secret-scan/`` (``SandboxVerifier.scan_commit``);
* whole files: a project is scanned before it is exported as a ZIP;
* single commands: ``/api/sandbox/verify/`` and
  ``SandboxVerifier.verify_single_command`` reject a command with a secret in
  it, for example a remote URL with a token, and the execution log stores the
  command redacted.

How it detects:

* ``RULES``: one regular expression per well-known credential format (cloud
  keys, Git hosting tokens, AI API keys, payment and chat tokens, private keys,
  credentials in URLs, ...). A rule only runs when one of its keywords appears
  in the text, so scanning a normal commit takes a few milliseconds.
* Two generic rules for ``password = "..."`` style assignments (in code and in
  ``.env`` files). They only fire when the value's Shannon entropy is at least
  ``GENERIC_MIN_ENTROPY`` bits per character and it is not a placeholder
  (``your-api-key``), a code reference (``settings.API_KEY``) or held by a name
  such as ``password_hash`` or ``token_url``. That keeps ordinary code, UUIDs
  and hashes out.
* File names that should never be committed: ``.env`` files (not
  ``.env.example``), SSH private keys, key stores.

A line can be marked as a known false positive with the comment
``pragma: allowlist secret`` (the detect-secrets convention). A finding never
contains the secret, only a short redacted preview.
"""

from __future__ import annotations

import bisect
import math
import posixpath
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import (
    Dict,
    Iterable,
    Iterator,
    List,
    Mapping,
    Optional,
    Sequence,
    Tuple,
    Union,
    cast,
)

# Comment that marks a line as a known false positive.
ALLOWLIST_PRAGMA = "pragma: allowlist secret"

# Generic assignments (``api_key = "..."``) only count as a secret when the
# value is at least this long and this random (bits per character). Random
# keys of 16+ characters are usually above 3.5; words and simple test
# passwords are below it.
GENERIC_MIN_LENGTH = 10
GENERIC_MIN_ENTROPY = 3.5

# The most characters one report scans. The pre-receive endpoint refuses
# larger input instead of scanning part of it.
MAX_SCAN_CHARS = 1_000_000

# What a value looks like when it is a placeholder, not a real secret.
PLACEHOLDER_MARKERS = (
    "example",
    "placeholder",
    "changeme",
    "change_me",
    "change-me",
    "your_",
    "your-",
    "dummy",
    "redacted",
    "xxxx",
    "****",
    "<",
    ">",
    "${",
    "{{",
    "%(",
)


# "{token}" in an f-string or str.format template.
_TEMPLATE_FIELD = re.compile(r"\{[A-Za-z_][A-Za-z0-9_.\[\]]*\}")


@dataclass(frozen=True)
class SecretRule:
    """One credential format."""

    id: str
    description: str
    pattern: "re.Pattern[str]"
    # Lower-case strings; the rule is skipped unless one is in the text.
    keywords: Tuple[str, ...] = ()
    # Regex group that holds the secret itself (0 = the whole match).
    group: Union[int, str] = 0
    # Skip values that look like placeholders or documentation examples.
    skip_placeholders: bool = False
    # Minimum Shannon entropy of the secret, for the generic rules.
    min_entropy: Optional[float] = None
    # Generic rules are not reported on a line a specific rule already flagged.
    generic: bool = False


def _rule(
    rule_id: str,
    description: str,
    regex: str,
    keywords: Sequence[str] = (),
    *,
    group: Union[int, str] = 0,
    flags: int = 0,
    skip_placeholders: bool = False,
    min_entropy: Optional[float] = None,
    generic: bool = False,
) -> SecretRule:
    return SecretRule(
        id=rule_id,
        description=description,
        pattern=re.compile(regex, flags),
        keywords=tuple(k.lower() for k in keywords),
        group=group,
        skip_placeholders=skip_placeholders,
        min_entropy=min_entropy,
        generic=generic,
    )


def _pem(rule_id: str, description: str, label: str) -> SecretRule:
    # The header alone (in a tutorial, say) is not a key: require key material
    # after it.
    return _rule(
        rule_id,
        description,
        r"-----BEGIN " + label + r"-----[\s\S]{0,200}?[A-Za-z0-9+/=]{40}",
        ["private key"],
    )


# Characters that may surround a token, so that a longer word is not matched.
_END = r"(?![A-Za-z0-9_\-])"
_START = r"(?<![A-Za-z0-9_\-])"

_GENERIC_KEYS = (
    r"secret|token|passw(?:or)?d|api[_\-]?key|apikey|access[_\-]?key|"
    r"auth[_\-]?key|client[_\-]?secret|private[_\-]?key|credentials?"
)
# Name parts that mean the value is not a secret even though the name
# contains a keyword: password_hash, token_url, secret_name, fake_token, ...
IGNORED_NAME_PARTS = frozenset(
    {
        "hash",
        "hashed",
        "digest",
        "checksum",
        "fingerprint",
        "sha",
        "sha1",
        "sha256",
        "sha512",
        "md5",
        "uuid",
        "id",
        "url",
        "uri",
        "path",
        "file",
        "filename",
        "name",
        "type",
        "length",
        "len",
        "field",
        "header",
        "prefix",
        "pattern",
        "regex",
        "format",
        "endpoint",
        "public",
        "expiry",
        "expires",
        "expiration",
        "count",
        "label",
        "fake",
        "mock",
        "dummy",
    }
)
_DOTTED_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+,?")

# Passwords in connection URLs that are well-known local development defaults.
COMMON_DEV_PASSWORDS = frozenset(
    {"password", "postgres", "root", "admin", "secret", "pass", "guest", "test"}
)

RULES: Tuple[SecretRule, ...] = (
    # --- Private keys -----------------------------------------------------
    _pem("rsa-private-key", "RSA private key", "RSA PRIVATE KEY"),
    _pem("openssh-private-key", "OpenSSH private key", "OPENSSH PRIVATE KEY"),
    _pem("ec-private-key", "EC private key", "EC PRIVATE KEY"),
    _pem("dsa-private-key", "DSA private key", "DSA PRIVATE KEY"),
    _pem("pkcs8-private-key", "PKCS #8 private key", "PRIVATE KEY"),
    _pem(
        "encrypted-private-key",
        "Encrypted private key",
        "ENCRYPTED PRIVATE KEY",
    ),
    _pem("pgp-private-key", "PGP private key block", "PGP PRIVATE KEY BLOCK"),
    _rule(
        "putty-private-key",
        "PuTTY private key",
        r"PuTTY-User-Key-File-[23]: [a-z0-9\-]+",
        ["putty-user-key-file"],
    ),
    # --- Cloud providers --------------------------------------------------
    _rule(
        "aws-access-key-id",
        "AWS access key ID",
        r"\b(?:AKIA|ASIA|ABIA|ACCA)[A-Z0-9]{16}\b",
        ["akia", "asia", "abia", "acca"],
        skip_placeholders=True,
    ),
    _rule(
        "aws-secret-access-key",
        "AWS secret access key",
        r"(?i)aws_?secret_?(?:access_?)?key[\"']?\s*(?:=|:|=>)\s*[\"']?"
        r"([A-Za-z0-9/+=]{40})(?![A-Za-z0-9/+=])",
        ["aws"],
        group=1,
        skip_placeholders=True,
    ),
    _rule(
        "google-api-key",
        "Google API key",
        r"\bAIza[0-9A-Za-z_\-]{35}" + _END,
        ["aiza"],
    ),
    _rule(
        "google-oauth-client-secret",
        "Google OAuth client secret",
        r"\bGOCSPX-[0-9A-Za-z_\-]{28}" + _END,
        ["gocspx-"],
    ),
    _rule(
        "gcp-service-account-key",
        "Google Cloud service account key",
        r"\"private_key_id\"\s*:\s*\"[a-f0-9]{40}\"",
        ["private_key_id"],
    ),
    _rule(
        "azure-storage-account-key",
        "Azure storage account key",
        r"AccountKey=[A-Za-z0-9+/]{86}==",
        ["accountkey="],
    ),
    _rule(
        "digitalocean-token",
        "DigitalOcean token",
        r"\bdo[opr]_v1_[a-f0-9]{64}\b",
        ["_v1_"],
    ),
    _rule(
        "heroku-api-key",
        "Heroku API key",
        r"(?i)\bheroku[a-z0-9_.\-]*[\"']?\s*(?:=|:|=>)\s*[\"']?"
        r"([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})\b",
        ["heroku"],
        group=1,
    ),
    _rule(
        "hashicorp-vault-token",
        "HashiCorp Vault token",
        r"\bhvs\.[A-Za-z0-9_\-]{90,120}" + _END,
        ["hvs."],
    ),
    _rule(
        "doppler-token",
        "Doppler token",
        r"\bdp\.(?:pt|st|ct|sa|scim)\.[A-Za-z0-9]{40,44}\b",
        ["dp."],
    ),
    _rule(
        "supabase-token",
        "Supabase access token",
        r"\bsbp_[a-f0-9]{40}\b",
        ["sbp_"],
    ),
    # --- Code hosting, packages and developer tools -----------------------
    _rule(
        "github-pat",
        "GitHub personal access token",
        r"\bghp_[A-Za-z0-9]{36}\b",
        ["ghp_"],
    ),
    _rule(
        "github-oauth-token",
        "GitHub OAuth access token",
        r"\bgho_[A-Za-z0-9]{36}\b",
        ["gho_"],
    ),
    _rule(
        "github-user-to-server-token",
        "GitHub App user-to-server token",
        r"\bghu_[A-Za-z0-9]{36}\b",
        ["ghu_"],
    ),
    _rule(
        "github-server-to-server-token",
        "GitHub App installation token",
        r"\bghs_[A-Za-z0-9]{36}\b",
        ["ghs_"],
    ),
    _rule(
        "github-refresh-token",
        "GitHub refresh token",
        r"\bghr_[A-Za-z0-9]{36,76}\b",
        ["ghr_"],
    ),
    _rule(
        "github-fine-grained-pat",
        "GitHub fine-grained personal access token",
        r"\bgithub_pat_[A-Za-z0-9]{22}_[A-Za-z0-9]{59}\b",
        ["github_pat_"],
    ),
    _rule(
        "gitlab-pat",
        "GitLab personal access token",
        r"\bglpat-[A-Za-z0-9_\-]{20}" + _END,
        ["glpat-"],
    ),
    _rule("npm-token", "npm access token", r"\bnpm_[A-Za-z0-9]{36}\b", ["npm_"]),
    _rule(
        "pypi-token",
        "PyPI upload token",
        r"\bpypi-AgEIcHlwaS5vcmc[A-Za-z0-9_\-]{50,}",
        ["pypi-ageichlwas5vcmc"],
    ),
    _rule(
        "atlassian-api-token",
        "Atlassian API token",
        r"\bATATT3[A-Za-z0-9_\-=]{180,200}",
        ["atatt3"],
    ),
    _rule(
        "postman-api-key",
        "Postman API key",
        r"\bPMAK-[a-f0-9]{24}-[a-f0-9]{34}\b",
        ["pmak-"],
    ),
    _rule(
        "linear-api-key",
        "Linear API key",
        r"\blin_api_[A-Za-z0-9]{40}\b",
        ["lin_api_"],
    ),
    _rule(
        "grafana-service-account-token",
        "Grafana service account token",
        r"\bglsa_[A-Za-z0-9]{32}_[A-Fa-f0-9]{8}\b",
        ["glsa_"],
    ),
    _rule(
        "new-relic-user-key",
        "New Relic user API key",
        r"\bNRAK-[A-Z0-9]{27}\b",
        ["nrak-"],
    ),
    # --- AI providers ------------------------------------------------------
    _rule(
        "openai-api-key",
        "OpenAI API key",
        r"\bsk-[A-Za-z0-9]{20}T3BlbkFJ[A-Za-z0-9]{20}\b",
        ["t3blbkfj"],
    ),
    _rule(
        "openai-project-key",
        "OpenAI project or service account key",
        r"\bsk-(?:proj|svcacct|admin)-[A-Za-z0-9_\-]{40,200}" + _END,
        ["sk-proj-", "sk-svcacct-", "sk-admin-"],
    ),
    _rule(
        "anthropic-api-key",
        "Anthropic API key",
        r"\bsk-ant-(?:api|admin)\d{2}-[A-Za-z0-9_\-]{80,120}" + _END,
        ["sk-ant-"],
    ),
    _rule(
        "huggingface-token",
        "Hugging Face access token",
        r"\bhf_[A-Za-z0-9]{34,40}\b",
        ["hf_"],
    ),
    _rule(
        "replicate-token",
        "Replicate API token",
        r"\br8_[A-Za-z0-9]{37}\b",
        ["r8_"],
    ),
    # --- Payments, e-mail and messaging -----------------------------------
    _rule(
        "stripe-secret-key",
        "Stripe secret or restricted key",
        r"\b(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{24,99}\b",
        ["sk_live_", "sk_test_", "rk_live_", "rk_test_"],
    ),
    _rule(
        "stripe-webhook-secret",
        "Stripe webhook signing secret",
        r"\bwhsec_[A-Za-z0-9]{32,}\b",
        ["whsec_"],
    ),
    _rule(
        "square-access-token",
        "Square access token",
        r"(?:\bEAAA[A-Za-z0-9_\-]{60}|\bsq0atp-[A-Za-z0-9_\-]{22})" + _END,
        ["eaaa", "sq0atp-"],
    ),
    _rule(
        "square-oauth-secret",
        "Square OAuth secret",
        r"\bsq0csp-[A-Za-z0-9_\-]{43}" + _END,
        ["sq0csp-"],
    ),
    _rule(
        "shopify-token",
        "Shopify access token",
        r"\bshp(?:at|ca|pa|ss)_[a-fA-F0-9]{32}\b",
        ["shpat_", "shpca_", "shppa_", "shpss_"],
    ),
    _rule("twilio-api-key", "Twilio API key", r"\bSK[0-9a-fA-F]{32}\b", ["sk"]),
    _rule(
        "sendgrid-api-key",
        "SendGrid API key",
        r"\bSG\.[A-Za-z0-9_\-]{22}\.[A-Za-z0-9_\-]{43}" + _END,
        ["sg."],
    ),
    _rule(
        "mailgun-api-key",
        "Mailgun API key",
        r"\bkey-[0-9a-f]{32}\b",
        ["key-"],
    ),
    _rule(
        "mailchimp-api-key",
        "Mailchimp API key",
        r"\b[0-9a-f]{32}-us[0-9]{1,2}\b",
        ["-us"],
    ),
    _rule(
        "slack-bot-token",
        "Slack bot token",
        r"\bxoxb-[0-9]{10,13}-[0-9]{10,13}-[A-Za-z0-9]{24,34}\b",
        ["xoxb-"],
    ),
    _rule(
        "slack-user-token",
        "Slack user token",
        r"\bxox[pe]-[0-9]{10,13}-[0-9]{10,13}-[0-9]{10,13}-[A-Za-z0-9]{28,34}\b",
        ["xoxp-", "xoxe-"],
    ),
    _rule(
        "slack-app-token",
        "Slack app-level token",
        r"\bxapp-[0-9]-[A-Z0-9]{9,12}-[0-9]{10,13}-[a-z0-9]{64}\b",
        ["xapp-"],
    ),
    _rule(
        "slack-webhook-url",
        "Slack incoming webhook URL",
        r"https://hooks\.slack\.com/services/T[A-Z0-9]{8,10}/B[A-Z0-9]{8,12}"
        r"/[A-Za-z0-9]{24}",
        ["hooks.slack.com"],
    ),
    _rule(
        "discord-webhook-url",
        "Discord webhook URL",
        r"https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/webhooks/[0-9]{17,20}"
        r"/[A-Za-z0-9_\-]{60,68}",
        ["discord"],
    ),
    _rule(
        "discord-bot-token",
        "Discord bot token",
        _START + r"[MNO][A-Za-z0-9_\-]{23,25}\.[A-Za-z0-9_\-]{6}\."
        r"[A-Za-z0-9_\-]{27,38}" + _END,
        ["discord"],
    ),
    _rule(
        "telegram-bot-token",
        "Telegram bot token",
        r"\b[0-9]{8,10}:AA[A-Za-z0-9_\-]{33}" + _END,
        [":aa"],
    ),
    _rule(
        "facebook-access-token",
        "Facebook access token",
        r"\bEAACEdEose0cBA[0-9A-Za-z]{20,}\b",
        ["eaacedeose0cba"],
    ),
    _rule(
        "firebase-cloud-messaging-key",
        "Firebase Cloud Messaging server key",
        r"\bAAAA[A-Za-z0-9_\-]{7}:[A-Za-z0-9_\-]{140}" + _END,
        ["aaaa"],
    ),
    # --- Generic -----------------------------------------------------------
    _rule(
        "json-web-token",
        "JSON Web Token",
        r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}",
        ["eyj"],
    ),
    _rule(
        "credentials-in-url",
        "Password in a connection URL",
        r"(?i)\b(?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|rediss?|amqps?|"
        r"mssql|https?|ftp)://(?P<user>[^\s:/@\"'`]{1,100}):"
        r"(?P<value>[^\s@/\"'`]{3,200})@[A-Za-z0-9.\-]+",
        ["://"],
        group="value",
        skip_placeholders=True,
    ),
    _rule(
        "generic-secret",
        "Hard-coded secret",
        r"(?i)(?<![A-Za-z0-9_.\-])(?P<name>[a-z0-9_.\-]{0,40}(?:"
        + _GENERIC_KEYS
        + r")[a-z0-9_.\-]{0,40})[\"']?\s*(?::=|=>|[:=])\s*(?P<quote>[\"'`])"
        + r"(?P<value>[^\"'`\s]{"
        + str(GENERIC_MIN_LENGTH)
        + r",150})(?P=quote)",
        [
            "secret",
            "token",
            "password",
            "passwd",
            "api_key",
            "api-key",
            "apikey",
            "access_key",
            "access-key",
            "auth_key",
            "auth-key",
            "private_key",
            "private-key",
            "credential",
        ],
        group="value",
        skip_placeholders=True,
        min_entropy=GENERIC_MIN_ENTROPY,
        generic=True,
    ),
    _rule(
        "generic-secret-env",
        "Hard-coded secret in an environment file",
        r"(?m)^[ \t]*(?:export[ \t]+)?(?P<name>[A-Z0-9_]{0,40}(?:"
        + _GENERIC_KEYS.upper()
        + r")[A-Z0-9_]{0,40})[ \t]*=[ \t]*(?P<value>[^\s\"'#]{"
        + str(GENERIC_MIN_LENGTH)
        + r",150})[ \t]*$",
        [
            "secret",
            "token",
            "password",
            "passwd",
            "api_key",
            "apikey",
            "access_key",
            "auth_key",
            "private_key",
            "credential",
        ],
        group="value",
        skip_placeholders=True,
        min_entropy=GENERIC_MIN_ENTROPY,
        generic=True,
    ),
)

# File names that should never be committed, whatever is in them.
_ENV_FILE = re.compile(r"^\.env(?:\.[A-Za-z0-9_\-]+)*$")
_ENV_TEMPLATE_PARTS = {"example", "sample", "template", "dist", "defaults", "schema"}
_PRIVATE_KEY_FILES = {"id_rsa", "id_dsa", "id_ecdsa", "id_ed25519"}
_KEY_STORE_SUFFIXES = (".p12", ".pfx", ".jks", ".keystore", ".ppk")
_CREDENTIAL_FILES = {".netrc", ".pgpass", ".htpasswd", ".git-credentials"}


def shannon_entropy(value: str) -> float:
    """Shannon entropy of ``value`` in bits per character."""
    if not value:
        return 0.0
    length = len(value)
    return -sum(
        count / length * math.log2(count / length) for count in Counter(value).values()
    )


def looks_like_placeholder(value: str) -> bool:
    lowered = value.lower()
    if any(marker in lowered for marker in PLACEHOLDER_MARKERS):
        return True
    if _TEMPLATE_FIELD.fullmatch(value):
        return True  # "{api_key}": a format string field
    # "aaaaaaaaaa", "0000000000"
    return len(set(lowered)) <= 2


def name_is_ignored(name: str) -> bool:
    """True for names like ``password_hash`` or ``tokenUrl`` that hold no secret."""
    snake = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).lower()
    return any(part in IGNORED_NAME_PARTS for part in re.split(r"[_.\-]+", snake))


def looks_like_code_reference(value: str) -> bool:
    """True for values that are code, a URL or a path rather than a secret."""
    if "://" in value or value.startswith(("/", "./", "../", "~/")):
        return True
    if "(" in value or value.endswith((",", ";")):
        return True
    # settings.SECRET_KEY, os.environ
    return _DOTTED_NAME.fullmatch(value) is not None


def redact_value(value: str) -> str:
    """A preview that identifies a secret to its owner without disclosing it."""
    shown = 4 if len(value) >= 16 else 2
    return f"{value[:shown]}… ({len(value)} chars)"


@dataclass(frozen=True)
class SecretFinding:
    rule_id: str
    description: str
    path: str
    line: int  # 1-based line in the new file, 0 for a finding about the file name
    preview: str

    @property
    def location(self) -> str:
        where = self.path or "input"
        return f"{where}:{self.line}" if self.line else where

    def as_dict(self) -> Dict[str, object]:
        return {
            "rule": self.rule_id,
            "description": self.description,
            "path": self.path,
            "line": self.line,
            "preview": self.preview,
        }


def command_secret_feedback(findings: Sequence[SecretFinding]) -> str:
    """Feedback for a terminal command that contains a secret."""
    what = findings[0].description if findings else "secret"
    return (
        f"Careful: this command contains what looks like a {what}. Never type "
        "credentials into commands: they end up in your shell history, and a "
        "token inside a remote URL is saved in .git/config. Use a credential "
        "helper or an environment variable instead, and revoke this one."
    )


def educational_warning(findings: Sequence[SecretFinding]) -> str:
    """The friendly explanation shown when a commit or export is refused."""
    if not findings:
        return ""
    count = len(findings)
    lines = [
        f"Stopped: this looks like it contains {count} secret"
        f"{'' if count == 1 else 's'}. Secrets should never be committed.",
    ]
    for finding in findings[:10]:
        detail = f" ({finding.preview})" if finding.line else ""
        lines.append(f"  - {finding.location}: {finding.description}{detail}")
    if count > 10:
        lines.append(f"  - ... and {count - 10} more")
    lines += [
        "",
        "Why: everything you commit stays in the repository history, even after a "
        "later commit deletes it. Anyone with a copy of the repository (a clone, a "
        "fork, an exported ZIP) can read it, and bots scan public repositories for "
        "keys within minutes of a push.",
        "",
        "What to do:",
        "  1. Take the value out of the code and read it from an environment "
        'variable instead, e.g. os.environ["API_KEY"] or process.env.API_KEY.',
        "  2. Keep local secrets in a .env file and list it in .gitignore "
        '(echo ".env" >> .gitignore; if it was already staged: git rm --cached '
        ".env). Commit a .env.example with placeholder values for others.",
        "  3. Treat the secret as leaked: revoke or rotate it with the provider.",
        "  4. If an earlier commit already contains it, rewrite the history: "
        "git filter-repo --invert-paths --path .env removes the file from every "
        "commit, git filter-repo --replace-text <file> replaces the value.",
        "",
        f"False positive? Add the comment '{ALLOWLIST_PRAGMA}' to that line.",
    ]
    return "\n".join(lines)


@dataclass
class ScanReport:
    findings: List[SecretFinding] = field(default_factory=list)
    scanned_files: int = 0
    scanned_lines: int = 0
    truncated: bool = False
    duration_ms: float = 0.0

    @property
    def blocked(self) -> bool:
        return bool(self.findings)

    @property
    def warning(self) -> str:
        return educational_warning(self.findings)

    def as_dict(self) -> Dict[str, object]:
        return {
            "blocked": self.blocked,
            "findings": [finding.as_dict() for finding in self.findings],
            "warning": self.warning,
            "scanned_files": self.scanned_files,
            "scanned_lines": self.scanned_lines,
            "truncated": self.truncated,
            "scan_ms": round(self.duration_ms, 3),
        }


@dataclass
class _FileDiff:
    path: str
    added: List[Tuple[int, str]] = field(default_factory=list)
    deleted: bool = False


_HUNK = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def parse_added_lines(diff: str) -> Tuple[List[_FileDiff], bool]:
    """
    The lines a unified diff adds, per file that still exists afterwards, with
    their line numbers in the new file. The second value is False when the text
    has no diff structure at all (no file headers, no hunks).
    """
    files: List[_FileDiff] = []
    current: Optional[_FileDiff] = None
    structured = False
    old_left = new_left = new_line = 0

    for raw in diff.split("\n"):
        line = raw[:-1] if raw.endswith("\r") else raw
        if line.startswith("diff --git "):
            old_left = new_left = 0  # a hunk with wrong counts ends here
        if old_left > 0 or new_left > 0:
            tag = line[:1]
            if tag == "+":
                if current is not None:
                    current.added.append((new_line, line[1:]))
                new_line += 1
                new_left -= 1
            elif tag == "-":
                old_left -= 1
            elif tag != "\\":  # "\ No newline at end of file" is not a line
                new_line += 1
                new_left -= 1
                old_left -= 1
            continue

        if line.startswith("diff --git "):
            structured = True
            target = line.rsplit(" b/", 1)[-1] if " b/" in line else ""
            current = _FileDiff(path=target)
            files.append(current)
        elif line.startswith("deleted file mode") and current is not None:
            current.deleted = True
        elif line.startswith("+++ "):
            structured = True
            target = line[4:].split("\t", 1)[0].strip()
            if target == "/dev/null":
                if current is not None:
                    current.deleted = True
                continue
            path = target[2:] if target.startswith("b/") else target
            if current is None or current.added or current.path not in ("", path):
                current = _FileDiff(path=path)
                files.append(current)
            else:
                current.path = path
        else:
            hunk = _HUNK.match(line)
            if hunk:
                structured = True
                old_left = int(hunk.group(1)) if hunk.group(1) is not None else 1
                new_line = int(hunk.group(2))
                new_left = int(hunk.group(3)) if hunk.group(3) is not None else 1
                if current is None:
                    current = _FileDiff(path="")
                    files.append(current)

    return [f for f in files if not f.deleted], structured


class SecretScanner:
    """Finds credentials in commit diffs, files and commands."""

    def __init__(
        self,
        rules: Sequence[SecretRule] = RULES,
        max_chars: int = MAX_SCAN_CHARS,
    ) -> None:
        self.rules = tuple(rules)
        self.max_chars = max_chars

    # --- Entry points -----------------------------------------------------

    def scan_diff(self, diff: str) -> ScanReport:
        """Scan the lines a unified diff adds (what a commit would introduce)."""
        started = time.perf_counter()
        report = ScanReport()
        files, structured = parse_added_lines(diff)
        if not structured and diff.strip():
            # Not a diff: scan all of it rather than nothing.
            files = [
                _FileDiff(path="", added=list(enumerate(diff.split("\n"), start=1)))
            ]
        budget = self.max_chars
        for file in files:
            report.scanned_files += 1
            text = "\n".join(content for _, content in file.added)
            if not text.strip():
                continue
            name_finding = self.scan_path(file.path)
            if name_finding:
                report.findings.append(name_finding)
            if len(text) > budget:
                report.truncated = True
                text = text[:budget]
            budget -= len(text)
            numbers = [number for number, _ in file.added]
            report.findings.extend(self._scan(text, file.path, numbers))
            report.scanned_lines += text.count("\n") + 1
            if budget <= 0:
                report.truncated = True
                break
        report.duration_ms = (time.perf_counter() - started) * 1000
        return report

    def scan_files(
        self, files: Union[Mapping[str, str], Iterable[Tuple[str, str]]]
    ) -> ScanReport:
        """
        Scan whole files, e.g. everything a project export would contain.
        ``files`` maps paths to contents, or is a list of ``(path, content)``.
        """
        started = time.perf_counter()
        report = ScanReport()
        budget = self.max_chars
        items = cast(
            Iterable[Tuple[str, str]],
            files.items() if isinstance(files, Mapping) else files,
        )
        for path, content in items:
            report.scanned_files += 1
            text = content or ""
            if not text.strip():
                continue
            name_finding = self.scan_path(path)
            if name_finding:
                report.findings.append(name_finding)
            if len(text) > budget:
                report.truncated = True
                text = text[:budget]
            budget -= len(text)
            report.findings.extend(self._scan(text, path))
            report.scanned_lines += text.count("\n") + 1
            if budget <= 0:
                report.truncated = True
                break
        report.duration_ms = (time.perf_counter() - started) * 1000
        return report

    def scan_text(self, text: str, path: str = "") -> List[SecretFinding]:
        """Findings in one piece of text, e.g. a command or a commit message."""
        return self._scan(text[: self.max_chars], path)

    def scan_path(self, path: str) -> Optional[SecretFinding]:
        """A finding when the file name itself should never be committed."""
        if not path:
            return None
        normalized = path.replace("\\", "/")
        name = posixpath.basename(normalized)
        if _ENV_FILE.match(name):
            parts = set(name.lower().split(".")[2:])
            if parts & _ENV_TEMPLATE_PARTS:
                return None
            return SecretFinding("env-file", "Environment file (.env)", path, 0, name)
        lowered = name.lower()
        if lowered in _PRIVATE_KEY_FILES or lowered.endswith(_KEY_STORE_SUFFIXES):
            return SecretFinding(
                "private-key-file", "Private key or key store file", path, 0, name
            )
        if lowered in _CREDENTIAL_FILES or normalized.endswith(".aws/credentials"):
            return SecretFinding("credentials-file", "Credentials file", path, 0, name)
        return None

    def secret_values(self, text: str) -> List[str]:
        """
        The raw secrets found in ``text``, for in-process use only (e.g. to build
        filter-repo replacements). Never put these in a response or a log.
        """
        return [value for value, _, _ in self._matches(text)]

    def redact(self, text: str, replacement: str = "[REDACTED]") -> str:
        """``text`` with every secret found in it replaced."""
        for value in sorted(set(self.secret_values(text)), key=len, reverse=True):
            text = text.replace(value, replacement)
        return text

    # --- Internals --------------------------------------------------------

    def _matches(self, text: str) -> Iterator[Tuple[str, SecretRule, "re.Match[str]"]]:
        """Yield ``(secret, rule, match)`` for every secret in ``text``."""
        lowered = text.lower()
        for rule in self.rules:
            if rule.keywords and not any(k in lowered for k in rule.keywords):
                continue
            for match in rule.pattern.finditer(text):
                value = match.group(rule.group)
                if not value:
                    continue
                if rule.skip_placeholders and looks_like_placeholder(value):
                    continue
                if (
                    rule.min_entropy is not None
                    and shannon_entropy(value) < rule.min_entropy
                ):
                    continue
                groups = match.groupdict()
                if rule.generic and (
                    name_is_ignored(groups.get("name") or "")
                    or looks_like_code_reference(value)
                ):
                    continue
                if "user" in groups and (
                    value == groups["user"] or value.lower() in COMMON_DEV_PASSWORDS
                ):
                    continue
                yield value, rule, match

    def _scan(
        self, text: str, path: str, line_numbers: Optional[Sequence[int]] = None
    ) -> List[SecretFinding]:
        findings: List[SecretFinding] = []
        seen = set()
        specific_lines = set()
        line_starts: List[int] = []
        lines: List[str] = []
        for value, rule, match in self._matches(text):
            if not line_starts:
                lines = text.split("\n")
                offset = 0
                for content in lines:
                    line_starts.append(offset)
                    offset += len(content) + 1
            index = bisect.bisect_right(line_starts, match.start()) - 1
            if ALLOWLIST_PRAGMA in lines[index].lower():
                continue
            number = line_numbers[index] if line_numbers else index + 1
            if rule.generic and number in specific_lines:
                continue
            if not rule.generic:
                specific_lines.add(number)
            key = (rule.id, number, value)
            if key in seen:
                continue
            seen.add(key)
            findings.append(
                SecretFinding(
                    rule.id, rule.description, path, number, redact_value(value)
                )
            )
        return findings


default_scanner = SecretScanner()


def redact_secrets(text: str) -> str:
    """``text`` with every secret the default scanner finds replaced."""
    return default_scanner.redact(text)
