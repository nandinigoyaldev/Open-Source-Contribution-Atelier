import base64
import logging
import os
import secrets
import sys
from datetime import timedelta
from pathlib import Path

import dj_database_url
import stripe
from corsheaders.defaults import default_headers as default_cors_headers

# pyrefly: ignore [missing-import]
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

from config.auth import TOKEN_BLACKLIST_ENABLED

logger = logging.getLogger(__name__)

TESTING = "test" in sys.argv or "pytest" in sys.modules

WS_AUTH_MIGRATION = True
WS_TOKEN_TIMEOUT = 3600

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")

STRIPE_PUBLISHABLE_KEY = os.getenv("STRIPE_PUBLISHABLE_KEY")
STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY")
STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET")

stripe.api_key = STRIPE_SECRET_KEY


SECRET_KEY = os.getenv("SECRET_KEY", "").strip()
if not SECRET_KEY:
    if TESTING:
        SECRET_KEY = secrets.token_urlsafe(50)
    else:
        raise ImproperlyConfigured("SECRET_KEY environment variable is not set")
if len(SECRET_KEY) < 50:
    raise ImproperlyConfigured("SECRET_KEY must be at least 50 characters long")

# Signs the head and retention anchors of the audit hash chains. SECRET_KEY is
# used when it is empty. See docs/AUDIT_EVENTS.md before changing either.
AUDIT_CHAIN_KEY = os.getenv("AUDIT_CHAIN_KEY", "").strip()

# Base64 encoded 32-byte key for AES-GCM field encryption.
# Can be a comma-separated list of keys to support double-read during key rotation.
FIELD_ENCRYPTION_KEY_RAW = os.getenv("FIELD_ENCRYPTION_KEY", "")
if FIELD_ENCRYPTION_KEY_RAW:
    if "," in FIELD_ENCRYPTION_KEY_RAW:
        FIELD_ENCRYPTION_KEY = [
            k.strip() for k in FIELD_ENCRYPTION_KEY_RAW.split(",") if k.strip()
        ]
    else:
        FIELD_ENCRYPTION_KEY = FIELD_ENCRYPTION_KEY_RAW.strip()
else:
    if TESTING:
        FIELD_ENCRYPTION_KEY = base64.urlsafe_b64encode(
            secrets.token_bytes(32)
        ).decode()
    else:
        raise ImproperlyConfigured(
            "FIELD_ENCRYPTION_KEY environment variable is not set"
        )

ENCRYPTION_MASTER_KEY_VERSION = os.getenv("ENCRYPTION_MASTER_KEY_VERSION", "v1")
_raw_master_keys = os.getenv("ENCRYPTION_MASTER_KEYS", "").strip()
ENCRYPTION_MASTER_KEYS = {}
if _raw_master_keys:
    for _entry in _raw_master_keys.split(","):
        _entry = _entry.strip()
        if ":" in _entry:
            _ver, _key = _entry.split(":", 1)
            ENCRYPTION_MASTER_KEYS[_ver.strip()] = _key.strip()

# Master keys for tenant-scoped encryption (see docs/TENANT_ENCRYPTION.md): "id:key,id:key" where
# each key is a urlsafe-base64 32-byte key (the same format as FIELD_ENCRYPTION_KEY), and the id of
# the one that encrypts. Left unset, the feature raises when used and nothing else is affected.
TENANT_ENCRYPTION_KEYS = os.getenv("TENANT_ENCRYPTION_KEYS", "")
TENANT_ENCRYPTION_PRIMARY_KEY = os.getenv("TENANT_ENCRYPTION_PRIMARY_KEY", "")

DEBUG = os.getenv("DEBUG", "False") == "True"


# Explicit environment designation, independent of DEBUG. Used below to make
# sure DEBUG=True (and the wildcard CORS it enables) can never silently reach
# a production deployment.
DJANGO_ENV = os.getenv("DJANGO_ENV", "development")
# ──────────────────────────────────────────
# Security Headers
# ──────────────────────────────────────────

# Prevent browsers from MIME-sniffing responses away from their declared
# Content-Type.
SECURE_CONTENT_TYPE_NOSNIFF = True

# Prevent application pages from being embedded in frames.
X_FRAME_OPTIONS = "DENY"

# Keep HSTS disabled for local development. Production defaults to one year.
SECURE_HSTS_SECONDS = int(
    os.getenv(
        "SECURE_HSTS_SECONDS",
        "0" if DEBUG else "31536000",
    )
)

SECURE_HSTS_INCLUDE_SUBDOMAINS = os.getenv(
    "SECURE_HSTS_INCLUDE_SUBDOMAINS",
    "True",
).lower() in {"1", "true", "yes", "on"}

# HSTS preload is opt-in because enabling it has long-lived operational impact.
SECURE_HSTS_PRELOAD = os.getenv(
    "SECURE_HSTS_PRELOAD",
    "False",
).lower() in {"1", "true", "yes", "on"}

# Restrictive default Content Security Policy.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self' https://cdn.jsdelivr.net; "
    "style-src 'self' https://cdn.jsdelivr.net https://fonts.googleapis.com; "
    "img-src 'self' data: blob: https://*.amazonaws.com; "
    "connect-src 'self' wss://localhost:* wss://*.vercel.app; "
    "font-src 'self' https://cdn.jsdelivr.net https://fonts.gstatic.com; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
)

# ── Content Security Policy (CSP) & Reporting ────────────────────────────────
# When True, CSP is emitted as Content-Security-Policy-Report-Only instead of blocking.
CSP_REPORT_ONLY = os.getenv("CSP_REPORT_ONLY", "false").lower() in {
    "1",
    "true",
    "yes",
    "on",
}
# Reporting endpoint URI for CSP violation reports
CSP_REPORT_URI = os.getenv("CSP_REPORT_URI", "/api/security/csp-report/")
# Reporting-Endpoints group name for modern Reporting API v3
CSP_REPORT_TO_GROUP = os.getenv("CSP_REPORT_TO_GROUP", "csp-endpoint")
# Dedicated report-only policy override (defaults to CONTENT_SECURITY_POLICY if empty)
CONTENT_SECURITY_POLICY_REPORT_ONLY = os.getenv(
    "CONTENT_SECURITY_POLICY_REPORT_ONLY", ""
)

# Session & CSRF Cookie Security
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG


TESTING = "test" in sys.argv or "pytest" in sys.modules

# Reverse Proxy Security Settings for Hugging Face Spaces & Vercel
USE_X_FORWARDED_HOST = True
USE_X_FORWARDED_PORT = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")


def _parse_allowed_hosts(raw: str) -> list[str]:
    return [host.strip() for host in raw.split(",") if host.strip()]


def _validate_allowed_hosts(hosts: list[str]) -> list[str]:
    if not DEBUG and "*" in hosts:
        raise ImproperlyConfigured(
            "ALLOWED_HOSTS must not contain '*' when DEBUG=False. "
            "Set ALLOWED_HOSTS to a comma-separated list of the hostnames "
            "this backend is served from."
        )
    return hosts


ALLOWED_HOSTS = _parse_allowed_hosts(os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1"))
if TESTING and "testserver" not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append("testserver")

# Render injects the public hostname at runtime under this variable; the
# generated onrender.com domain cannot be known ahead of time in render.yaml.
_render_hostname = os.getenv("RENDER_EXTERNAL_HOSTNAME", "").strip()
if _render_hostname and _render_hostname not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_render_hostname)

ALLOWED_HOSTS = _validate_allowed_hosts(ALLOWED_HOSTS)

CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if origin.strip()
]

# Auto-include FRONTEND_URL if set and not already in the list
_frontend_url = os.getenv("FRONTEND_URL", "").strip().rstrip("/")
if _frontend_url and _frontend_url not in CORS_ALLOWED_ORIGINS:
    CORS_ALLOWED_ORIGINS.append(_frontend_url)

for _co in [
    "https://open-source-contribution-atelier.vercel.app",
    "https://nandinigoyaldev-atelier-backend.hf.space",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]:
    if _co not in CORS_ALLOWED_ORIGINS:
        CORS_ALLOWED_ORIGINS.append(_co)


CORS_ALLOW_ALL_ORIGINS = DEBUG and not TESTING

# The frontend is on another origin, so the browser only lets it read X-Request-ID (to show or
# report it next to an error) when the header is exposed, and only lets it send one when it is allowed.
CORS_EXPOSE_HEADERS = [
    "X-Request-ID",
    # Rate limit state, so browser clients can read it (see docs/API/rate-limits.md).
    "X-RateLimit-Limit",
    "X-RateLimit-Remaining",
    "X-RateLimit-Reset",
    "X-RateLimit-Tier",
    "X-RateLimit-Policy",
    "Retry-After",
    # AI tutor daily token budget (see docs/API/rate-limits.md).
    "X-AI-Token-Budget-Limit",
    "X-AI-Token-Budget-Remaining",
    "X-AI-Token-Budget-Reset",
    "X-AI-Token-Budget-Scope",
    "X-AI-Token-Budget-Warning",
    # Version tag of a learning journal entry, for If-Match on the next save (issue #3734).
    "ETag",
]
CORS_ALLOW_HEADERS = [*default_cors_headers, "x-request-id", "if-match"]


def _validate_cors_allowed_origins(origins: list[str]) -> list[str]:
    return origins


CORS_ALLOWED_ORIGINS = _validate_cors_allowed_origins(CORS_ALLOWED_ORIGINS)

if not DEBUG and not TESTING:
    import urllib.parse

    from django.core.exceptions import ImproperlyConfigured

    if not CORS_ALLOWED_ORIGINS:
        raise ImproperlyConfigured(
            "CORS_ALLOWED_ORIGINS cannot be empty in production."
        )

    for origin in CORS_ALLOWED_ORIGINS:
        if "*" in origin:
            raise ImproperlyConfigured(
                f"Insecure CORS origin '{origin}': Wildcard origins are not permitted when DEBUG=False."
            )
        parsed = urllib.parse.urlparse(origin)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ImproperlyConfigured(
                f"Invalid CORS origin '{origin}': Every origin in CORS_ALLOWED_ORIGINS "
                "must include a valid scheme ('http://' or 'https://') and domain name."
            )

CORS_ALLOW_CREDENTIALS = True
if DEBUG:
    if DJANGO_ENV == "production":
        # CORS_ALLOW_ALL_ORIGINS + CORS_ALLOW_CREDENTIALS together let any
        # website make authenticated, cookie/credential-bearing requests to
        # this API. That's fine for local development, but must never reach
        # production silently just because DEBUG was left on by mistake.
        raise ImproperlyConfigured(
            "Refusing to start: DEBUG=True while DJANGO_ENV=production. "
            "This would also silently enable CORS_ALLOW_ALL_ORIGINS together "
            "with CORS_ALLOW_CREDENTIALS, letting any website make "
            "authenticated requests to this API. Set DEBUG=False (or "
            "DJANGO_ENV to something other than 'production') to continue."
        )
    CORS_ALLOW_ALL_ORIGINS = True
else:
    CORS_ALLOW_ALL_ORIGINS = False

INSTALLED_APPS = [
    # "daphne",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_filters",
    "django_prometheus",
    "celery_prometheus_exporter",
    "drf_spectacular",
    "corsheaders",
    "rest_framework",
    "rest_framework_simplejwt",
    "rest_framework_simplejwt.token_blacklist",
    # ── Django-allauth ─────────────────────────────────────────────────────────
    "django.contrib.sites",
    "allauth",
    "allauth.account",
    "apps.billing",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.github",
    "apps.accounts",
    "apps.errors",
    "apps.cache",
    "apps.core",
    "apps.audit",
    "apps.localization",
    "apps.content",
    "apps.progress",
    "apps.challenges",
    "apps.accessibility",
    "apps.sandbox",
    "apps.organizations",
    "apps.webhooks",
    "apps.data_exports",
    "apps.notes",
    "apps.recommendations",
    "apps.rbac",
    "apps.uploads",
    "graphene_django",
    "apps.moderation",
    "apps.events",
    "apps.portfolio",
    "apps.feature_flags",
    "apps.issues",
    "apps.gamification",
    "apps.ai_tutor",
    "apps.project_health",
    "apps.flashcards",
    "django_q",
    "apps.monitoring",
    "waffle",
    "apps.plugins.apps.PluginsConfig",
    "apps.oauth",
    "apps.security",
    "apps.deduplication",
    # ── Scaffolded Apps ────────────────────────────────────────────────────────
    "apps.burnout_detection",
    "apps.advanced_search",
    "apps.feature_requests",
    "apps.issue_categorization",
    "apps.issue_quality_ci",
    "apps.issue_routing",
    "apps.onboarding",
    "apps.pr_review_bot",
    "apps.skills_matching",
    "apps.experiments",
    "apps.feed",
    "apps.dx_testing",
    "apps.dx_analytics",
    "apps.dependency_graph",
    "apps.issue_quality",
    "apps.ml_triage",
    "apps.learning_analytics",
    "apps.learning_journal",
    "apps.study_groups",
    "apps.mentorship",
]


# Cache backends are selected with channel layers below (Redis or LocMem fallback).

# Rate Limit Tiers (anonymous: 100/hr, authenticated: 1000/hr, premium: 10000/hr, heavy: 10/min)
API_RATE_LIMIT_ANON = os.getenv("API_RATE_LIMIT_ANON", "100/hour")
API_RATE_LIMIT_AUTH = os.getenv("API_RATE_LIMIT_AUTH", "1000/hour")
API_RATE_LIMIT_PREMIUM = os.getenv("API_RATE_LIMIT_PREMIUM", "10000/hour")
API_RATE_LIMIT_HEAVY = os.getenv("API_RATE_LIMIT_HEAVY", "10/minute")
API_RATE_LIMIT_WINDOW = int(os.getenv("API_RATE_LIMIT_WINDOW", "3600"))

# Rate Limit Categories (Issue #3061: Auth 5/min, Reads 60/min, Writes 20/min)
RATE_LIMIT_AUTH_CATEGORY = os.getenv("RATE_LIMIT_AUTH_CATEGORY", "5/minute")
RATE_LIMIT_API_READS = os.getenv("RATE_LIMIT_API_READS", "60/minute")
RATE_LIMIT_API_WRITES = os.getenv("RATE_LIMIT_API_WRITES", "20/minute")
RATE_LIMIT_PREMIUM_MULTIPLIER = int(os.getenv("RATE_LIMIT_PREMIUM_MULTIPLIER", "5"))
DISABLE_RATE_LIMITING = os.getenv("DISABLE_RATE_LIMITING", "False").lower() in (
    "true",
    "1",
    "yes",
)
# Token-bucket burst limits per organization subscription tier (apps/core/throttling.py)
ORGANIZATION_TOKEN_BUCKET_TIERS = {
    "free": {
        "rate_per_minute": int(os.getenv("RATE_LIMIT_ORG_FREE_PER_MIN", "60")),
        "capacity": int(os.getenv("RATE_LIMIT_ORG_FREE_BURST", "10")),
    },
    "pro": {
        "rate_per_minute": int(os.getenv("RATE_LIMIT_ORG_PRO_PER_MIN", "300")),
        "capacity": int(os.getenv("RATE_LIMIT_ORG_PRO_BURST", "30")),
    },
    "enterprise": {
        "rate_per_minute": int(os.getenv("RATE_LIMIT_ORG_ENTERPRISE_PER_MIN", "1200")),
        "capacity": int(os.getenv("RATE_LIMIT_ORG_ENTERPRISE_BURST", "100")),
    },
}
ENABLE_TENANT_TOKEN_BUCKET_MIDDLEWARE = os.getenv(
    "ENABLE_TENANT_TOKEN_BUCKET_MIDDLEWARE", "false"
).lower() in ("true", "1", "yes", "on")

# Chat WebSocket Rate Limiting
CHAT_WS_RATE_LIMIT_MAX_REQUESTS = int(
    os.getenv("CHAT_WS_RATE_LIMIT_MAX_REQUESTS", "30")
)
CHAT_WS_RATE_LIMIT_WINDOW_SECONDS = int(
    os.getenv("CHAT_WS_RATE_LIMIT_WINDOW_SECONDS", "60")
)
CHAT_WS_RATE_LIMIT_LOG_WARN_INTERVAL = int(
    os.getenv("CHAT_WS_RATE_LIMIT_LOG_WARN_INTERVAL", "60")
)

# ──────────────────────────────────────────
# Redis / Channels (graceful fallback when Redis is down)
# ──────────────────────────────────────────
from config.channel_layers import build_channel_and_cache_config, is_redis_available

ENV_REDIS_URL = os.getenv("REDIS_URL", "")
CHECK_REDIS_URL = ENV_REDIS_URL or "redis://127.0.0.1:6379/0"

_channel_cfg = build_channel_and_cache_config()
REDIS_URL = _channel_cfg.get("REDIS_URL") or CHECK_REDIS_URL
CHANNEL_LAYERS = _channel_cfg["CHANNEL_LAYERS"]
CACHES = _channel_cfg["CACHES"]
CHANNEL_LAYER_BACKEND = _channel_cfg["CHANNEL_LAYER_BACKEND"]

# ── Rate Limit Backend Selection ("redis" | "local") ───────────────────────
_default_rate_limit_backend = (
    "redis" if is_redis_available(CHECK_REDIS_URL) and ENV_REDIS_URL else "local"
)
RATE_LIMIT_BACKEND = os.getenv(
    "RATE_LIMIT_BACKEND", _default_rate_limit_backend
).lower()
RATE_LIMIT_REDIS_URL = ENV_REDIS_URL or CHECK_REDIS_URL

# ── Distributed WebSocket / Redis Streams Pub/Sub Backplane ────────────────
STUDY_GROUP_STREAM_MAXLEN = int(os.getenv("STUDY_GROUP_STREAM_MAXLEN", "1000"))
REDIS_STREAMS_ENABLED = os.getenv("REDIS_STREAMS_ENABLED", "true").lower() in (
    "1",
    "true",
    "yes",
    "on",
)

PERF_TRACK_SAMPLE_RATE = 0.1  # 10% sampling

MIDDLEWARE = [
    "django_prometheus.middleware.PrometheusBeforeMiddleware",
    "apps.monitoring.middleware.tracing_middleware.TracingMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "config.security_middleware.ContentSecurityPolicyMiddleware",
    # Middleware below may need the database or Redis, which the health probes must
    # not depend on. CORS and security stay above so the probes keep their headers.
    "apps.health.middleware.HealthProbeMiddleware",
    "apps.core.middleware.perf_tracking.PerformanceTrackingMiddleware",
    "apps.core.middleware.db_pool_monitor.DatabasePoolMonitorMiddleware",
    "apps.core.middleware.db_pool_monitor.DatabaseConnectionReaperMiddleware",
    "apps.core.middleware.request_id.RequestIdMiddleware",
    "config.middleware.DatabaseConnectionGuardMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "apps.core.middleware.compression.AdaptiveCompressionMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "apps.localization.middleware.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.organizations.middleware.TenantSchemaMiddleware",
    "apps.core.middleware.tenant.TenantContextMiddleware",  # tenant scoping (issue #1940)
    "apps.core.middleware.request_logging_context.RequestLoggingContextMiddleware",
    "config.logging_middleware.RequestResponseLoggingMiddleware",
    "apps.audit.middleware.AuditContextMiddleware",
    "apps.audit.middleware.AuditContextMiddleware",
    "config.raw_middleware.ReadAfterWriteMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "apps.cache.audit_middleware.AuditLogMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.core.middleware.AdminAuditMiddleware",
    "waffle.middleware.WaffleMiddleware",
    "apps.feature_flags.middleware.FeatureFlagsMiddleware",
    "apps.core.middleware.ratelimit.RateLimitMiddleware",
    "apps.sandbox.middleware.SandboxExecutionLogMiddleware",
    "apps.core.middleware.api_version.APIVersionMiddleware",
    "apps.webhooks.middleware.WebhookSignatureMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "django_prometheus.middleware.PrometheusAfterMiddleware",
]

# Response compression (apps/core/middleware/compression.py). Bodies smaller than
# COMPRESSION_MIN_SIZE bytes are sent as is. Brotli quality 5 came out smaller than
# gzip level 6 on curriculum JSON at about the same CPU cost; 11 is far too slow for
# per-request use (backend/scripts/benchmark_compression.py).
COMPRESSION_MIN_SIZE = int(os.getenv("COMPRESSION_MIN_SIZE", "1024"))
COMPRESSION_BROTLI_QUALITY = int(os.getenv("COMPRESSION_BROTLI_QUALITY", "5"))

if TESTING:
    INSTALLED_APPS.append("nplusone.ext.django")
    MIDDLEWARE.insert(0, "nplusone.ext.django.NPlusOneMiddleware")
    NPLUSONE_RAISE = True
    SILENCED_SYSTEM_CHECKS = ["perf.E001"]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],  # ✅ ADDED: For email templates
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.feature_flags.context_processors.feature_flags",
            ],
        },
    }
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# ── Database Connection Pooling & Keepalives ───────────────────────────────
USE_PGBOUNCER = os.getenv("USE_PGBOUNCER", "false").lower() in (
    "true",
    "1",
    "yes",
    "on",
)
_default_conn_max_age = "0" if USE_PGBOUNCER else "60"
CONN_MAX_AGE = int(os.getenv("CONN_MAX_AGE", _default_conn_max_age))
CONN_HEALTH_CHECKS = os.getenv("CONN_HEALTH_CHECKS", "true").lower() in (
    "true",
    "1",
    "yes",
    "on",
)
DB_CONNECT_TIMEOUT = int(os.getenv("DB_CONNECT_TIMEOUT", "10"))
DB_IDLE_IN_TRANSACTION_TIMEOUT_SECONDS = int(
    os.getenv("DB_IDLE_IN_TRANSACTION_TIMEOUT_SECONDS", "300")
)
DB_REAPER_PROBE_INTERVAL_SECONDS = int(
    os.getenv("DB_REAPER_PROBE_INTERVAL_SECONDS", "30")
)
DB_REAPER_TERMINATE_ORPHANS = os.getenv(
    "DB_REAPER_TERMINATE_ORPHANS", "false"
).lower() in ("true", "1", "yes", "on")

if TESTING and not os.getenv("DATABASE_URL"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        },
        "replica": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        },
    }
else:
    DATABASES = {
        "default": dj_database_url.config(
            default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
            conn_max_age=CONN_MAX_AGE,
            conn_health_checks=CONN_HEALTH_CHECKS,
        ),
        "replica": dj_database_url.config(
            env="REPLICA_DATABASE_URL",
            default=os.getenv("DATABASE_URL") or f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
            conn_max_age=CONN_MAX_AGE,
            conn_health_checks=CONN_HEALTH_CHECKS,
        ),
    }

# Optional dedicated replica for analytics/reporting reads.  It is deliberately
# absent unless DB_REPLICA_HOST is configured so deployments without a
# dedicated replica continue to use the primary without introducing a second
# database alias.
_db_replica_host = os.getenv("DB_REPLICA_HOST", "").strip()
if _db_replica_host:
    _read_replica = DATABASES["default"].copy()
    _read_replica["HOST"] = _db_replica_host
    _read_replica["PORT"] = os.getenv("DB_REPLICA_PORT", _read_replica.get("PORT", ""))
    if os.getenv("DB_REPLICA_NAME"):
        _read_replica["NAME"] = os.getenv("DB_REPLICA_NAME")
    if os.getenv("DB_REPLICA_USER"):
        _read_replica["USER"] = os.getenv("DB_REPLICA_USER")
    if os.getenv("DB_REPLICA_PASSWORD"):
        _read_replica["PASSWORD"] = os.getenv("DB_REPLICA_PASSWORD")
    if os.getenv("DB_REPLICA_ENGINE"):
        _read_replica["ENGINE"] = os.getenv("DB_REPLICA_ENGINE")
    DATABASES["read_replica"] = _read_replica

for db_name, db_config in DATABASES.items():
    db_config["CONN_MAX_AGE"] = CONN_MAX_AGE
    db_config["CONN_HEALTH_CHECKS"] = CONN_HEALTH_CHECKS
    if db_config.get("ENGINE") in (
        "django.db.backends.postgresql",
        "django_prometheus.db.backends.postgresql",
    ):
        db_config["ENGINE"] = "django_prometheus.db.backends.postgresql"
        # Disable server-side cursors to avoid issues with PgBouncer transaction pooling
        db_config["DISABLE_SERVER_SIDE_CURSORS"] = True
        opts = dict(db_config.get("OPTIONS") or {})
        opts.setdefault("connect_timeout", DB_CONNECT_TIMEOUT)
        opts.setdefault("keepalives", 1)
        opts.setdefault(
            "keepalives_idle", int(os.getenv("DB_TCP_KEEPALIVES_IDLE", "60"))
        )
        opts.setdefault(
            "keepalives_interval", int(os.getenv("DB_TCP_KEEPALIVES_INTERVAL", "10"))
        )
        opts.setdefault(
            "keepalives_count", int(os.getenv("DB_TCP_KEEPALIVES_COUNT", "5"))
        )
        db_config["OPTIONS"] = opts
    elif "sqlite3" in db_config.get("ENGINE", ""):
        db_config["ENGINE"] = "django_prometheus.db.backends.sqlite3"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
DB_MAX_CONNECTIONS = int(os.getenv("DB_MAX_CONNECTIONS", "97"))

DATABASE_ROUTERS = ["config.db_router.PrimaryReplicaRouter"]


# ── Read Replica Configuration ─────────────────────────────────────────────
# Each entry must match a key in DATABASES. Omit or set to [] to disable.
DATABASE_REPLICAS = [
    {"NAME": "replica", "WEIGHT": int(os.getenv("REPLICA_WEIGHT", "1"))},
]

# Seconds after a write before a user's reads are redirected back to replicas.
READ_AFTER_WRITE_SECONDS = int(os.getenv("READ_AFTER_WRITE_SECONDS", "5"))

# PostgreSQL lock timeout for migrations (in milliseconds)
DATABASE_LOCK_TIMEOUT = int(os.getenv("DATABASE_LOCK_TIMEOUT", "5000"))

# Replication lag (seconds) above which /health/db/replication-lag returns 503.
REPLICA_LAG_ALERT_SECONDS = int(os.getenv("REPLICA_LAG_ALERT_SECONDS", "30"))

# Replication lag (seconds) above which the router stops sending reads to a replica and uses the
# primary instead. Defaults to READ_AFTER_WRITE_SECONDS, because past that window a user's own
# write is no longer pinned to the primary. 0 turns the check off. Lag is only measured on
# PostgreSQL replicas and is cached for REPLICA_LAG_CACHE_SECONDS.
REPLICA_MAX_LAG_SECONDS = float(
    os.getenv("REPLICA_MAX_LAG_SECONDS", str(READ_AFTER_WRITE_SECONDS))
)
REPLICA_LAG_CACHE_SECONDS = float(os.getenv("REPLICA_LAG_CACHE_SECONDS", "2"))
REPLICA_MAX_LAG_SECONDS = float(os.getenv("REPLICA_MAX_LAG_SECONDS", "2.0"))

# Seconds to wait before retrying a dead replica.
REPLICA_DEAD_TIMEOUT = int(os.getenv("REPLICA_DEAD_TIMEOUT", "60"))

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]

LANGUAGE_CODE = "en-us"

LANGUAGES = [
    ("en", "English"),
    ("es", "Spanish"),
    ("fr", "French"),
    ("de", "German"),
    ("zh-hans", "Simplified Chinese"),
]

TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

# Budgets for /api/graphql/graphql/, see docs/GRAPHQL_LIMITS.md.
GRAPHQL_MAX_QUERY_LENGTH = int(os.getenv("GRAPHQL_MAX_QUERY_LENGTH", "10000"))
GRAPHQL_MAX_DEPTH = int(os.getenv("GRAPHQL_MAX_DEPTH", "10"))
GRAPHQL_MAX_COMPLEXITY = int(os.getenv("GRAPHQL_MAX_COMPLEXITY", "1000"))
GRAPHQL_MAX_INTROSPECTION_DEPTH = int(
    os.getenv("GRAPHQL_MAX_INTROSPECTION_DEPTH", "20")
)
GRAPHQL_MAX_VARIABLES_BYTES = int(os.getenv("GRAPHQL_MAX_VARIABLES_BYTES", "16384"))
GRAPHQL_MAX_RESPONSE_BYTES = int(os.getenv("GRAPHQL_MAX_RESPONSE_BYTES", "1048576"))

# Persisted queries: production serves only allowlisted ids, raw queries are a
# dev escape hatch (defaults to DEBUG). See apps/graphql_gateway/persisted_queries.py.
GRAPHQL_ALLOW_RAW_QUERIES = (
    os.getenv("GRAPHQL_ALLOW_RAW_QUERIES", str(DEBUG)).lower() == "true"
)
GRAPHQL_PERSISTED_QUERIES_FILE = os.getenv(
    "GRAPHQL_PERSISTED_QUERIES_FILE",
    str(BASE_DIR / "apps" / "graphql_gateway" / "persisted_queries.json"),
)

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# ==============================================================================
# S3-Compatible Storage & Multi-Region Replication Settings
# ==============================================================================
USE_S3_STORAGE = os.getenv("USE_S3_STORAGE", "false").lower() in ("true", "1", "yes")
AWS_ACCESS_KEY_ID = os.getenv("AWS_ACCESS_KEY_ID")
AWS_SECRET_ACCESS_KEY = os.getenv("AWS_SECRET_ACCESS_KEY")
AWS_STORAGE_BUCKET_NAME = os.getenv("AWS_STORAGE_BUCKET_NAME", "atelier-media-primary")
AWS_S3_REGION_NAME = os.getenv("AWS_S3_REGION_NAME", "us-east-1")
AWS_S3_ENDPOINT_URL = os.getenv("AWS_S3_ENDPOINT_URL")
AWS_S3_CUSTOM_DOMAIN = os.getenv("AWS_S3_CUSTOM_DOMAIN")

# Dual-region bucket replication settings
AWS_S3_REPLICA_BUCKET_NAME = os.getenv(
    "AWS_S3_REPLICA_BUCKET_NAME", "atelier-media-replica"
)
AWS_S3_REPLICA_REGION_NAME = os.getenv("AWS_S3_REPLICA_REGION_NAME", "eu-central-1")
AWS_S3_REPLICA_ENDPOINT_URL = os.getenv("AWS_S3_REPLICA_ENDPOINT_URL")
AWS_S3_REPLICATION_ENABLED = os.getenv(
    "AWS_S3_REPLICATION_ENABLED", "true"
).lower() in (
    "true",
    "1",
    "yes",
)

# Immutable 1-year CDN edge caching header for static media
AWS_S3_OBJECT_PARAMETERS = {
    "CacheControl": "public, max-age=31536000, immutable",
}

INVOICE_PDF_DIR = os.getenv("INVOICE_PDF_DIR", str(BASE_DIR / "archives" / "invoices"))
INVOICE_PDF_BUCKET = os.getenv("INVOICE_PDF_BUCKET", "").strip()

STORAGES: dict[str, dict[str, object]] = {
    "default": {
        "BACKEND": (
            "config.storage.MediaS3Storage"
            if USE_S3_STORAGE
            else "django.core.files.storage.FileSystemStorage"
        ),
    },
    "invoice_pdfs": (
        {
            "BACKEND": "storages.backends.s3.S3Storage",
            "OPTIONS": {
                "bucket_name": INVOICE_PDF_BUCKET or AWS_STORAGE_BUCKET_NAME,
                "location": "private/invoices",
                "default_acl": "private",
                "querystring_auth": True,
                "custom_domain": None,
                "file_overwrite": False,
                "object_parameters": {
                    "CacheControl": "private, no-store",
                    "ServerSideEncryption": "AES256",
                },
            },
        }
        if (USE_S3_STORAGE or INVOICE_PDF_BUCKET)
        else {
            "BACKEND": "apps.billing.models.PrivateInvoiceFileSystemStorage",
            "OPTIONS": {
                "location": INVOICE_PDF_DIR,
                "base_url": None,
            },
        }
    ),
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}

if USE_S3_STORAGE:
    if AWS_S3_CUSTOM_DOMAIN:
        MEDIA_URL = f"https://{AWS_S3_CUSTOM_DOMAIN}/media/"
    elif AWS_S3_ENDPOINT_URL:
        MEDIA_URL = (
            f"{AWS_S3_ENDPOINT_URL.rstrip('/')}/{AWS_STORAGE_BUCKET_NAME}/media/"
        )
    else:
        MEDIA_URL = f"https://{AWS_STORAGE_BUCKET_NAME}.s3.{AWS_S3_REGION_NAME}.amazonaws.com/media/"
else:
    MEDIA_URL = "/media/"

MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Github App Configuration
GITHUB_APP = {
    "APP_ID": os.getenv("GITHUB_APP_ID"),
    "PRIVATE_KEY_PATH": os.getenv("GITHUB_PRIVATE_KEY_PATH"),
    "CLIENT_ID": os.getenv("GITHUB_CLIENT_ID"),
    "CLIENT_SECRET": os.getenv("GITHUB_CLIENT_SECRET"),
    "WEBHOOK_SECRET": os.getenv("GITHUB_WEBHOOK_SECRET"),
}
GITHUB_INSTALLATION_ID = os.getenv("GITHUB_INSTALLATION_ID")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")

# Used by the custom user-login OAuth flow (apps.accounts.views.GitHubOAuthStartView /
# GitHubOAuthCallbackView). Distinct from GITHUB_APP above, which is for the
# GitHub App integration (webhooks / API access), not user login.
GITHUB_CLIENT_ID = os.getenv("GITHUB_CLIENT_ID")
GITHUB_CLIENT_SECRET = os.getenv("GITHUB_CLIENT_SECRET")

# Deprecated aliases kept for backward compatibility with any existing
# deployments/.env files still using the old *_OAUTH_* naming. Remove
# once confirmed no active deployment relies on these.
GITHUB_OAUTH_CLIENT_ID = os.getenv("GITHUB_OAUTH_CLIENT_ID") or GITHUB_CLIENT_ID
GITHUB_OAUTH_CLIENT_SECRET = (
    os.getenv("GITHUB_OAUTH_CLIENT_SECRET") or GITHUB_CLIENT_SECRET
)

# Google Sign-In (apps.accounts.views.GoogleLoginView).
# GOOGLE_CLIENT_ID must match the client ID configured for the frontend
# (VITE_GOOGLE_CLIENT_ID) so ID-token audience checks pass.
# GOOGLE_CLIENT_SECRET is only required when the frontend uses the OAuth
# authorization-code flow (VITE_GOOGLE_OAUTH_FLOW=auth-code); the default
# implicit / access-token flow works without it.
GOOGLE_CLIENT_ID = os.getenv(
    "GOOGLE_CLIENT_ID",
    "27042928964-pbolsldqvdv2hfipblmrcf332evg83v8.apps.googleusercontent.com",
)
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")

# ── AI Tutor ────────────────────────────────────────────────────────────────────
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-3.5-turbo")
# Daily LLM token budget per user, reset at 00:00 UTC (apps/ai_tutor/token_budget.py).
# Admins can set per-user overrides and shared organization pools in the admin.
AI_TUTOR_FREE_DAILY_TOKENS = int(os.getenv("AI_TUTOR_FREE_DAILY_TOKENS", "10000"))
AI_TUTOR_PREMIUM_DAILY_TOKENS = int(os.getenv("AI_TUTOR_PREMIUM_DAILY_TOKENS", "50000"))
AI_TUTOR_FREE_DAILY_MESSAGES = int(os.getenv("AI_TUTOR_FREE_DAILY_MESSAGES", "50"))
AI_TUTOR_PREMIUM_DAILY_MESSAGES = int(
    os.getenv("AI_TUTOR_PREMIUM_DAILY_MESSAGES", "250")
)
# Responses carry X-AI-Token-Budget-Warning from this share of the budget on.
AI_TUTOR_TOKEN_WARNING_PERCENT = int(os.getenv("AI_TUTOR_TOKEN_WARNING_PERCENT", "90"))
# None: write each request's tokens straight to the ledger only when the cache is
# per process (LocMemCache), where the flush worker cannot see the counters.
AI_TUTOR_TOKEN_LEDGER_WRITE_THROUGH = None

# ── Discord Integration ────────────────────────────────────────────────────────
# Discord webhook URL for achievement announcements
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL")
# Whether to enable Discord announcements (can be disabled per environment)
DISCORD_ANNOUNCEMENTS_ENABLED = (
    os.getenv("DISCORD_ANNOUNCEMENTS_ENABLED", "true").lower() == "true"
)

# ── Internal Webhook Relay Signing & Verification ───────────────────────────
RELAY_WEBHOOK_SECRET = (
    os.getenv("RELAY_WEBHOOK_SECRET") or os.getenv("WEBHOOK_RELAY_SECRET") or SECRET_KEY
)
RELAY_TIMESTAMP_TOLERANCE_SECONDS = int(
    os.getenv("RELAY_TIMESTAMP_TOLERANCE_SECONDS", "30")
)
RELAY_NONCE_CACHE_TTL = int(os.getenv("RELAY_NONCE_CACHE_TTL", "300"))


# ── Web Push (VAPID) ───────────────────────────────────────────────────────────
# Blank/unset VAPID_PRIVATE_KEY keeps push mocked (see notifications.vapid).
VAPID_PRIVATE_KEY = os.getenv("VAPID_PRIVATE_KEY", "").strip()
VAPID_PUBLIC_KEY = os.getenv("VAPID_PUBLIC_KEY", "").strip()
VAPID_ADMIN_EMAIL = os.getenv("VAPID_ADMIN_EMAIL", "").strip()

# ── Email Configuration ────────────────────────────────────────────────────────
# Default: console backend (prints emails to stdout) — safe for dev/CI.
# Override EMAIL_BACKEND in production env with a real SMTP backend.
EMAIL_BACKEND = os.getenv(
    "EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend"
)
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "noreply@atelier.dev")

# ── Frontend URL for password reset links ────────────────────────────────────
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173")
SITE_NAME = os.getenv("SITE_NAME", "Open Source Contribution Atelier")

# ── Billing & Invoice Organization Metadata ──────────────────────────────────
# Optional overrides for PDF invoice issuer details. When blank, the billing
# PDF builder falls back to SITE_NAME, DEFAULT_FROM_EMAIL, and FRONTEND_URL.
BILLING_ORGANIZATION_NAME = os.getenv("BILLING_ORGANIZATION_NAME", "").strip()
BILLING_ORGANIZATION_ADDRESS = os.getenv("BILLING_ORGANIZATION_ADDRESS", "").strip()
BILLING_ORGANIZATION_EMAIL = os.getenv("BILLING_ORGANIZATION_EMAIL", "").strip()
BILLING_ORGANIZATION_PHONE = os.getenv("BILLING_ORGANIZATION_PHONE", "").strip()
BILLING_ORGANIZATION_WEBSITE = os.getenv("BILLING_ORGANIZATION_WEBSITE", "").strip()
BILLING_ORGANIZATION_TAX_ID = os.getenv("BILLING_ORGANIZATION_TAX_ID", "").strip()
BILLING_ORGANIZATION_REGISTRATION_NUMBER = os.getenv(
    "BILLING_ORGANIZATION_REGISTRATION_NUMBER", ""
).strip()
INVOICE_PDF_CACHE_TTL = int(os.getenv("INVOICE_PDF_CACHE_TTL", "3600"))

# ── Organization OIDC single sign-on (docs/ORGANIZATION_OIDC_SSO.md) ─────────
# Redirect URI registered at each organization's identity provider. Empty means
# "build it from the incoming request", which needs a correct Host header.
OIDC_SSO_REDIRECT_URI = os.getenv("OIDC_SSO_REDIRECT_URI", "").strip()
# Local development only: allow http:// providers and private/loopback hosts.
OIDC_SSO_ALLOW_LOCAL_PROVIDERS = os.getenv(
    "OIDC_SSO_ALLOW_LOCAL_PROVIDERS", "False"
).lower() in {"1", "true", "yes", "on"}

# ── Proxy / Load-Balancer Support ─────────────────────────────────────────────
# Number of trusted proxy hops in front of Django (e.g. Nginx + AWS ALB = 2).
# Used by throttles.py to extract the real client IP from X-Forwarded-For.
TRUSTED_PROXY_COUNT = int(os.getenv("TRUSTED_PROXY_COUNT", "0"))

# ── Password Reset ─────────────────────────────────────────────────────────────
# How many seconds a password reset token remains valid (15 minutes = 900 seconds).
PASSWORD_RESET_TIMEOUT_SECONDS = int(os.getenv("PASSWORD_RESET_TIMEOUT_SECONDS", "900"))
PASSWORD_RESET_TIMEOUT_MINUTES = int(os.getenv("PASSWORD_RESET_TIMEOUT_MINUTES", "15"))
# Most reset emails one account can get per hour, counted from its own tokens.
PASSWORD_RESET_MAX_PER_HOUR = int(os.getenv("PASSWORD_RESET_MAX_PER_HOUR", "5"))

# ── Email Address Verification ───────────────────────────────────────────────
# How many hours the link sent after signup stays valid.
EMAIL_VERIFICATION_TIMEOUT_HOURS = int(
    os.getenv("EMAIL_VERIFICATION_TIMEOUT_HOURS", "24")
)

# ── Organization Invitations ──────────────────────────────────────────────────
# How many days a signed organization invitation link remains valid.
ORGANIZATION_INVITATION_EXPIRY_DAYS = int(
    os.getenv("ORGANIZATION_INVITATION_EXPIRY_DAYS", "7")
)

# ── OTP Email Verification ───────────────────────────────────────────────────
# How many minutes an OTP verification code remains valid.
OTP_TIMEOUT_MINUTES = int(os.getenv("OTP_TIMEOUT_MINUTES", "10"))

# ── Suspicious Login Detection ───────────────────────────────────────────────
# Every password login is scored and saved in UserLoginHistory. Asking for an
# emailed code is off by default: turn it on only once email delivery works and
# the login page can send "email_code".
LOGIN_RISK_CONFIRMATION_ENABLED = os.getenv(
    "LOGIN_RISK_CONFIRMATION_ENABLED", "False"
).lower() in {"1", "true", "yes", "on"}
# A score above this needs confirmation.
LOGIN_RISK_THRESHOLD = int(os.getenv("LOGIN_RISK_THRESHOLD", "50"))
LOGIN_RISK_CODE_TIMEOUT_MINUTES = int(
    os.getenv("LOGIN_RISK_CODE_TIMEOUT_MINUTES", "10")
)
LOGIN_RISK_MAX_CODE_ATTEMPTS = int(os.getenv("LOGIN_RISK_MAX_CODE_ATTEMPTS", "5"))
LOGIN_RISK_MAX_CODES_PER_HOUR = int(os.getenv("LOGIN_RISK_MAX_CODES_PER_HOUR", "5"))
# Dotted path of the IP geolocation / ASN lookup. The default knows nothing and
# calls no outside service.
LOGIN_RISK_IP_PROVIDER = (
    os.getenv("LOGIN_RISK_IP_PROVIDER", "").strip()
    or "apps.accounts.services.ip_intelligence.OfflineIPIntelligence"
)

# ── API Versioning Configuration ──────────────────────────────────────────────
DEFAULT_API_VERSION = "1.0"
ALLOWED_API_VERSIONS = ["1.0"]
DEPRECATED_API_VERSIONS = {}
API_VERSION_DISCOVERY = {
    "1.0": {
        "status": "stable",
        "changelog_url": "/docs/changelog/v1.0",
        "sunset": None,
        "deprecation": None,
    }
}

REST_FRAMEWORK = {
    # ── Default Throttle Classes ─────────────────────────────────────────────
    "DATETIME_FORMAT": "%Y-%m-%dT%H:%M:%SZ",
    "DEFAULT_THROTTLE_CLASSES": [
        "apps.core.throttling.SlidingWindowAnonThrottle",
        "apps.core.throttling.SlidingWindowUserThrottle",
    ],
    # ── API Versioning ───────────────────────────────────────────────────────
    "DEFAULT_VERSIONING_CLASS": "apps.core.versioning.AcceptHeaderOrURLVersioning",
    "DEFAULT_VERSION": "1.0",
    "ALLOWED_VERSIONS": ["1.0"],
    "VERSION_PARAM": "version",
    # ── Throttle Rates ───────────────────────────────────────────────────────
    # Sandbox endpoints
    # Auth endpoints (brute-force + spam protection)
    "DEFAULT_THROTTLE_RATES": {
        # ── Global Tiers ──────────────────────────────────────────────────────
        "anon": os.getenv("RATE_LIMIT_ANON", API_RATE_LIMIT_ANON),
        "user": os.getenv("RATE_LIMIT_AUTH", API_RATE_LIMIT_AUTH),
        "premium": os.getenv("RATE_LIMIT_PREMIUM", API_RATE_LIMIT_PREMIUM),
        "heavy_operation": os.getenv("RATE_LIMIT_HEAVY", API_RATE_LIMIT_HEAVY),
        # ── Endpoint Categories (Issue #3061) ─────────────────────────────────
        "auth_category": RATE_LIMIT_AUTH_CATEGORY,
        "api_read": RATE_LIMIT_API_READS,
        "api_write": RATE_LIMIT_API_WRITES,
        # ── Sandbox ──────────────────────────────────────────────────────────
        "sandbox_anon": "10/minute",
        "sandbox_user": "10/minute",
        "sandbox_git_tools": os.getenv("RATE_SANDBOX_GIT_TOOLS", "30/minute"),
        "help_request": "5/hour",
        # ── Authentication ───────────────────────────────────────────────────
        "auth_login": os.getenv("RATE_AUTH_LOGIN", "5/minute"),
        "auth_signup": os.getenv("RATE_AUTH_SIGNUP", "10/hour"),
        "auth_token_refresh": os.getenv("RATE_AUTH_TOKEN_REFRESH", "30/minute"),
        "auth_otp_generate": os.getenv("RATE_AUTH_OTP_GENERATE", "3/minute"),
        "auth_otp_verify": os.getenv("RATE_AUTH_OTP_VERIFY", "5/minute"),
        "auth_password_reset": os.getenv("RATE_AUTH_PASSWORD_RESET", "3/hour"),
        "auth_password_reset_validate": os.getenv(
            "RATE_AUTH_PASSWORD_RESET_VALIDATE", "10/hour"
        ),
        "auth_oauth": os.getenv("RATE_AUTH_OAUTH", "20/minute"),
        "auth_github_callback": "5/minute",
        "auth_magic_link_request": os.getenv(
            "RATE_AUTH_MAGIC_LINK_REQUEST", "3/minute"
        ),
        "auth_magic_link_verify": os.getenv("RATE_AUTH_MAGIC_LINK_VERIFY", "5/minute"),
        "auth_email_verify": os.getenv("RATE_AUTH_EMAIL_VERIFY", "10/minute"),
        "auth_email_verification_resend": os.getenv(
            "RATE_AUTH_EMAIL_VERIFICATION_RESEND", "3/hour"
        ),
        # ── Chat ─────────────────────────────────────────────────────────────
        "chat_message": "30/minute",
        # ── Events ───────────────────────────────────────────────────────────
        "events_list": os.getenv("RATE_EVENTS_LIST", "60/minute"),
        # AI Tutor
        "ai_tutor": os.getenv("RATE_AI_TUTOR", "10/minute"),
        # Admin webhook replay (apps.webhooks.throttles)
        "webhook_replay": os.getenv("RATE_WEBHOOK_REPLAY", "10/minute"),
    },
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticatedOrReadOnly",
    ),
    "DEFAULT_SCHEMA_CLASS": "config.openapi.ThrottleAutoSchema",
    "EXCEPTION_HANDLER": "apps.accounts.exceptions.throttle_exception_handler",
}

# ============================================================
# ✅ UPDATED: SimpleJWT Configuration with Dynamic Salt
# ============================================================
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(
        days=int(os.getenv("ACCESS_TOKEN_LIFETIME_DAYS", "30"))
    ),
    "REFRESH_TOKEN_LIFETIME": timedelta(
        days=int(os.getenv("REFRESH_TOKEN_LIFETIME_DAYS", "365"))
    ),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
    # ✅ Custom token classes for dynamic salt
    "ACCESS_TOKEN_CLASS": ("apps.accounts.jwt.DynamicSaltAccessToken",),
    "REFRESH_TOKEN_CLASS": ("apps.accounts.jwt.DynamicSaltRefreshToken",),
    # ✅ Other JWT settings
    "ALGORITHM": "HS256",
    "SIGNING_KEY": SECRET_KEY,
    "VERIFYING_KEY": None,
    "AUDIENCE": None,
    "ISSUER": None,
    "JWK_URL": None,
    "LEEWAY": 0,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "AUTH_HEADER_NAME": "HTTP_AUTHORIZATION",
    "USER_ID_FIELD": "id",
    "USER_ID_CLAIM": "user_id",
    "USER_AUTHENTICATION_RULE": "rest_framework_simplejwt.authentication.default_user_authentication_rule",
    "AUTH_TOKEN_CLASSES": ("apps.accounts.jwt.DynamicSaltAccessToken",),
    "TOKEN_TYPE_CLAIM": "token_type",
    "TOKEN_USER_CLASS": "rest_framework_simplejwt.models.TokenUser",
    "JTI_CLAIM": "jti",
    "SLIDING_TOKEN_REFRESH_EXP_CLAIM": "refresh_exp",
    "SLIDING_TOKEN_LIFETIME": timedelta(minutes=30),
    "SLIDING_TOKEN_REFRESH_LIFETIME": timedelta(days=1),
}

# ──────────────────────────────────────────
# Django-allauth Configuration
# ──────────────────────────────────────────
SITE_ID = 1

SOCIALACCOUNT_PROVIDERS = {
    "github": {
        "APP": {
            "client_id": GITHUB_CLIENT_ID,
            "secret": GITHUB_CLIENT_SECRET,
        },
        "SCOPE": [
            "user",
            "repo",
            "read:user",
        ],
    },
    "google": {
        "APP": {
            "client_id": GOOGLE_CLIENT_ID,
            "secret": GOOGLE_CLIENT_SECRET,
        },
        "SCOPE": [
            "profile",
            "email",
        ],
    },
}

SOCIALACCOUNT_AUTO_SIGNUP = True
SOCIALACCOUNT_EMAIL_VERIFICATION = "optional"
SOCIALACCOUNT_ADAPTER = "apps.accounts.allauth_adapter.CustomSocialAccountAdapter"
ACCOUNT_EMAIL_REQUIRED = True
ACCOUNT_UNIQUE_EMAIL = True

# ──────────────────────────────────────────
# Django Channels + Notifications
# ──────────────────────────────────────────
INSTALLED_APPS += [
    "channels",
    "apps.notifications.apps.NotificationsConfig",
    "apps.dashboard.apps.DashboardConfig",
    "apps.predictions.apps.PredictionsConfig",
    "apps.chat.apps.ChatConfig",
    "django.contrib.postgres",
    "apps.search.apps.SearchConfig",
]

CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]
for _to in [
    "https://open-source-contribution-atelier.vercel.app",
    "https://nandinigoyaldev-atelier-backend.hf.space",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:8000",
]:
    if _to not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(_to)

if _render_hostname:
    _render_origin = f"https://{_render_hostname}"
    if _render_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(_render_origin)

CONTENT_SECURITY_POLICY = {
    "img-src": [
        "'self'",
        "blob:",
        "http://localhost:8000",
        "https://*.amazonaws.com",
        "data:",
    ],
}

CELERY_BEAT_SCHEDULE = {
    "sync-oss-issues-hourly": {
        "task": "apps.recommendations.tasks.sync_oss_issues",
        "schedule": 3600.0,  # Every hour
    },
    "report-db-connections": {
        "task": "config.tasks.report_db_connections",
        "schedule": 300.0,
    },
    "detect-user-burnout-risk-daily": {
        "task": "apps.burnout_detection.tasks.detect_user_burnout_risk",
        "schedule": 86400.0,  # Daily
    },
}

if not USE_S3_STORAGE:
    MEDIA_URL = "/media/"
    MEDIA_ROOT = os.path.join(BASE_DIR, "media")

# Cache timeout for Search API (in seconds) - Default: 1 hour
SEARCH_CACHE_TIMEOUT = 60 * 60

# DB query execution time threshold (ms) for slow search query logging.
SLOW_QUERY_THRESHOLD_MS = int(os.getenv("SLOW_QUERY_THRESHOLD_MS", "200"))

# ──────────────────────────────────────────
# Django-Q Configuration
# ──────────────────────────────────────────
# Use Redis as the broker when available; fall back to the ORM (SQLite/Postgres)
# so that local dev and CI work without a running Redis instance.
_q_broker: dict = (
    {"redis": ENV_REDIS_URL}
    if is_redis_available(CHECK_REDIS_URL) and ENV_REDIS_URL
    else {"orm": "default"}
)


# Shutdown behaviour (see docs/WORKER_SHUTDOWN.md): on SIGTERM the cluster stops
# pulling new tasks, lets running tasks finish for up to ``timeout`` seconds, and
# anything still unacknowledged is re-delivered after ``retry`` seconds.
# ``retry`` must stay larger than ``timeout`` and the worker container's
# ``stop_grace_period`` must be larger than ``timeout``.
def _parse_task_timeout(raw: str) -> int:
    """Return a positive integer timeout, or raise a clear error."""
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ImproperlyConfigured(
            f"Q_TASK_TIMEOUT must be a positive integer number of seconds, got {raw!r}"
        ) from None
    if value <= 0:
        raise ImproperlyConfigured(
            f"Q_TASK_TIMEOUT must be greater than 0 seconds, got {value}"
        )
    return value


Q_TASK_TIMEOUT = _parse_task_timeout(os.getenv("Q_TASK_TIMEOUT", "90"))
Q_CLUSTER = {
    "name": "atelier",
    "workers": 4,
    "timeout": Q_TASK_TIMEOUT,
    "retry": Q_TASK_TIMEOUT + 30,
    "queue_limit": 50,
    "bulk": 10,
    **_q_broker,
}
# ──────────────────────────────────────────
# Audit Logging
# ──────────────────────────────────────────
AUDIT_LOG_ENABLED = True

# ──────────────────────────────────────────
# Logging Configuration  (single canonical dict)
# ──────────────────────────────────────────
# Merges audit/JSON file logging (with request_id correlation) and
# console logging with sensitive-data masking.  Both sub-systems were
# previously defined as separate LOGGING dicts; Python's top-down
# execution meant only the second one ever took effect (issue #2008).
# ──────────────────────────────────────────
REQUEST_LOGGING_VERBOSITY = os.getenv("REQUEST_LOGGING_VERBOSITY", "minimal")


# Audit file handler is active unless we are running the test suite,
# where writing to disk is undesirable and would leave stale files.
# In read-only environments (e.g. Hugging Face Spaces, serverless) the
# app runs as a non-root user and cannot create BASE_DIR/audit.log, which
# would crash Django at startup; in that case the file handler is skipped
# and audit events fall back to the console handler only.
def _audit_log_writable(path: Path) -> bool:
    try:
        existed = path.exists()
        with open(path, "a"):
            pass
        if not existed and path.exists():
            try:
                path.unlink()
            except OSError:
                pass
        return True
    except OSError:
        return False


IS_HF_SPACE = bool(os.getenv("SPACE_ID") or os.getenv("HF_SPACE_ID"))
_default_audit_file = str(
    Path("/tmp/audit.log") if IS_HF_SPACE else BASE_DIR / "audit.log"
)
_audit_log_file = os.getenv("AUDIT_LOG_FILE", _default_audit_file)
_audit_file_enabled = bool(
    _audit_log_file and not TESTING and _audit_log_writable(Path(_audit_log_file))
)

_audit_handlers: list = ["console_audit"] + (
    ["file_audit"] if _audit_file_enabled else []
)

_log_format_is_json = (not DEBUG and not TESTING) or (
    os.getenv("LOG_FORMAT", "").lower() == "json"
    or os.getenv("STRUCTURED_LOGGING", "").lower() in ("true", "1", "yes")
)

_logging_handlers = {
    # General-purpose console handler: human-readable or structured JSON if LOG_FORMAT=json.
    "console": {
        "class": "logging.StreamHandler",
        "filters": ["request_id", "mask_sensitive_data"],
        "formatter": "structured_json" if _log_format_is_json else "verbose",
    },
    # Structured JSON console handler with full OpenTelemetry/request correlation.
    "json_console": {
        "class": "logging.StreamHandler",
        "filters": ["request_id", "mask_sensitive_data"],
        "formatter": "structured_json",
    },
    # Audit console handler: structured JSON with request correlation.
    "console_audit": {
        "class": "logging.StreamHandler",
        "filters": ["request_id", "mask_sensitive_data"],
        "formatter": "structured_json",
    },
    # Audit file handler: structured JSON with request correlation (resilient to permission errors).
    "file_audit": {
        "class": "config.logging_filters.ResilientFileHandler",
        "filename": _audit_log_file,
        "filters": ["request_id", "mask_sensitive_data"],
        "formatter": "structured_json",
        "delay": True,
    },
}


LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    # ── Filters ─────────────────────────────────────────────────────────────
    "filters": {
        # Injects request_id and user_id into every log record routed
        # through the audit pipeline so they appear in structured JSON.
        "request_id": {
            "()": "apps.core.logging_filters.RequestIdFilter",
        },
        # Masks PII (passwords, tokens, credit card digits) from log output.
        "mask_sensitive_data": {
            "()": "apps.core.logging.PIIRedactionFilter",
        },
        "pii_filter": {
            "()": "apps.core.logging.PIIRedactionFilter",
        },
    },
    # ── Formatters ──────────────────────────────────────────────────────────
    "formatters": {
        # Unified structured JSON formatter injecting timestamp, level, trace_id,
        # span_id, user_id, service, duration_ms, and message.
        "structured_json": {
            "()": "apps.core.logging.StructuredJsonFormatter",
        },
        "json_audit": {
            "()": "apps.core.logging.StructuredJsonFormatter",
        },
        # Human-readable formatter for general console output.
        "verbose": {
            "format": "{levelname} {asctime} [{request_id}] {module} {process:d} {thread:d} {message}",
            "style": "{",
        },
    },
    # ── Handlers ─────────────────────────────────────────────────────────────
    "handlers": _logging_handlers,
    # ── Loggers ──────────────────────────────────────────────────────────────
    "loggers": {
        # Dedicated audit logger — writes to both the audit console and
        # file handlers.  propagate=False prevents double-logging via root.
        "audit": {
            "handlers": _audit_handlers,
            "level": "INFO",
            "propagate": False,
        },
        # Django framework loggers: general console with PII masking.
        "django": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        "django.server": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
        # Application loggers: general console with PII masking.
        "apps": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": False,
        },
    },
    # Root logger catches everything not matched by a named logger above.
    "root": {
        "handlers": ["console"],
        "level": "INFO",
    },
}

GRAPHENE = {"SCHEMA": "config.schema.schema"}

# ──────────────────────────────────────────
# Curriculum JSON Path
# ──────────────────────────────────────────
# Path to the curriculum.json file used for module definitions and learning paths.
# Default resolves to frontend/public/content/curriculum.json relative to project root.
# Override with CURRICULUM_JSON_PATH env var for Docker/production deployments.
CURRICULUM_JSON_PATH = os.getenv(
    "CURRICULUM_JSON_PATH",
    str(
        (
            BASE_DIR / ".." / "frontend" / "public" / "content" / "curriculum.json"
        ).resolve()
    ),
)

CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "memory://")
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_STORE_EAGER_RESULT = True
CELERY_TASK_EAGER_PROPAGATES = True

# Waffle Feature Flags
WAFFLE_CREATE_MISSING_FLAGS = True
WAFFLE_FLAG_DEFAULT = False
# Environment name that FeatureFlag.environments is matched against
# (apps.feature_flags). Defaults to DJANGO_ENV.
FEATURE_FLAG_ENVIRONMENT = os.getenv("FEATURE_FLAG_ENVIRONMENT", DJANGO_ENV)

# ──────────────────────────────────────────
# Meilisearch Configurations
# ──────────────────────────────────────────
MEILI_URL = os.getenv("MEILI_URL", "http://localhost:7700")
MEILI_MASTER_KEY = os.getenv("MEILI_MASTER_KEY", "masterKey123")
MEILI_INDEX_NAME = os.getenv("MEILI_INDEX_NAME", "search_documents")

# Files are assembled outside MEDIA_ROOT and remain inaccessible until clean.
UPLOAD_QUARANTINE_ROOT = Path(
    os.getenv("UPLOAD_QUARANTINE_ROOT", BASE_DIR / "quarantine")
)
UPLOAD_MAX_SIZES = {
    "avatar": int(os.getenv("UPLOAD_AVATAR_MAX_BYTES", str(5 * 1024 * 1024))),
    "project": int(os.getenv("UPLOAD_PROJECT_MAX_BYTES", str(50 * 1024 * 1024))),
    "lesson": int(os.getenv("UPLOAD_LESSON_MAX_BYTES", str(50 * 1024 * 1024))),
}
UPLOAD_ALLOWED_TYPES = (
    "jpeg",
    "png",
    "webp",
    "gif",
    "svg",
    "pdf",
    "markdown",
    "text",
    "zip",
    "gzip",
)
UPLOAD_AVATAR_ALLOWED_TYPES = ("jpeg", "png", "webp", "gif", "svg")

# Resumable (offset-tracked) chunked uploads; see apps/uploads/resumable.py.
UPLOAD_RESUMABLE_CHUNK_SIZE = int(
    os.getenv("UPLOAD_RESUMABLE_CHUNK_SIZE", str(5 * 1024 * 1024))
)
UPLOAD_RESUMABLE_MAX_CHUNK_SIZE = int(
    os.getenv("UPLOAD_RESUMABLE_MAX_CHUNK_SIZE", str(8 * 1024 * 1024))
)
# A session with no accepted chunk for this long is expired and its data deleted
# (apps.uploads.tasks.expire_resumable_uploads, a Django-Q schedule every 15 minutes).
UPLOAD_RESUMABLE_TTL_HOURS = int(os.getenv("UPLOAD_RESUMABLE_TTL_HOURS", "24"))
UPLOAD_RESUMABLE_MAX_ACTIVE_PER_USER = int(
    os.getenv("UPLOAD_RESUMABLE_MAX_ACTIVE_PER_USER", "10")
)

CLAMAV_HOST = os.getenv("CLAMAV_HOST", "127.0.0.1")
CLAMAV_PORT = int(os.getenv("CLAMAV_PORT", "3310"))
CLAMAV_SOCKET = os.getenv("CLAMAV_SOCKET", "")
UPLOAD_SCAN_FAIL_CLOSED = os.getenv("UPLOAD_SCAN_FAIL_CLOSED", "true").lower() == "true"

# ──────────────────────────────────────────
# Database Backup Configuration
# ──────────────────────────────────────────
BACKUP_DIR = os.getenv("BACKUP_DIR", str(BASE_DIR / "backups"))
BACKUP_RETENTION_DAYS = int(os.getenv("BACKUP_RETENTION_DAYS", "30"))

# ──────────────────────────────────────────
# Sentry Configuration
# ──────────────────────────────────────────
SENTRY_DSN = os.getenv("SENTRY_DSN")
if SENTRY_DSN:
    import sentry_sdk
    from sentry_sdk.integrations.django import DjangoIntegration

    sentry_sdk.init(
        dsn=SENTRY_DSN,
        integrations=[DjangoIntegration()],
        traces_sample_rate=float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "1.0")),
        send_default_pii=False,
    )


# ──────────────────────────────────────────
# Audit Trail Configuration
# ──────────────────────────────────────────
def _parse_audit_retention_days(raw: str | None) -> int:
    if raw is None:
        return 90
    try:
        days = int(raw)
        if days > 0:
            return days
    except ValueError:
        pass
    raise ImproperlyConfigured("AUDIT_RETENTION_DAYS must be a positive integer")


AUDIT_RETENTION_DAYS = _parse_audit_retention_days(os.getenv("AUDIT_RETENTION_DAYS"))
AUDIT_ARCHIVE_DIR = os.getenv("AUDIT_ARCHIVE_DIR", str(BASE_DIR / "archives" / "audit"))
AUDIT_ARCHIVE_BATCH_SIZE = int(os.getenv("AUDIT_ARCHIVE_BATCH_SIZE", "5000"))
# Set to keep archives in a private object storage bucket instead of local disk.
AUDIT_ARCHIVE_BUCKET = os.getenv("AUDIT_ARCHIVE_BUCKET", "").strip()
if AUDIT_ARCHIVE_BUCKET:
    STORAGES["audit_archive"] = {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": AUDIT_ARCHIVE_BUCKET,
            "location": "audit",
            "default_acl": "private",
            "querystring_auth": True,
            "custom_domain": None,
            "file_overwrite": False,
            "object_parameters": {"ServerSideEncryption": "AES256"},
        },
    }
# The daily checkpoint job POSTs the chain heads here. Empty means log only.
AUDIT_CHECKPOINT_URL = os.getenv("AUDIT_CHECKPOINT_URL", "").strip()

# ──────────────────────────────────────────
# Content Security Policy (CSP)
# ──────────────────────────────────────────
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
    "img-src 'self' data: https:; "
    "font-src 'self' data: https: https://fonts.gstatic.com; "
    "object-src 'none'; "
    "frame-ancestors 'none';"
)

# ──────────────────────────────────────────
# Multi-Channel Notification Infrastructure
# ──────────────────────────────────────────
NOTIFICATION_CHANNELS = {
    "in_app": "apps.notifications.channels.in_app_channel.InAppChannel",
    "email": "apps.notifications.channels.email_channel.EmailChannel",
    "push": "apps.notifications.channels.push_channel.PushChannel",
    "sms": "apps.notifications.channels.sms_channel.SMSChannel",
    "webhook": "apps.notifications.channels.webhook_channel.WebhookChannel",
    "slack": "apps.notifications.channels.slack_channel.SlackChannel",
}

# ── Notification delivery ledger (see docs/NOTIFICATION_DELIVERY_LEDGER.md) ──
# Tries a delivery gets before it is dead-lettered (permanent failures skip the remaining tries).
NOTIFICATION_MAX_ATTEMPTS = int(os.getenv("NOTIFICATION_MAX_ATTEMPTS", "3"))
# A worker that holds a delivery for longer than this is assumed to have died.
NOTIFICATION_CLAIM_LEASE_SECONDS = int(
    os.getenv("NOTIFICATION_CLAIM_LEASE_SECONDS", "120")
)
# A pending delivery nobody picked up for this long is queued again by the recovery sweep.
NOTIFICATION_STALE_AFTER_SECONDS = int(
    os.getenv("NOTIFICATION_STALE_AFTER_SECONDS", "300")
)
# Being rate limited defers a delivery instead of failing it, at most this many times.
NOTIFICATION_RATE_LIMIT_MAX_DEFERRALS = int(
    os.getenv("NOTIFICATION_RATE_LIMIT_MAX_DEFERRALS", "5")
)
NOTIFICATION_RATE_LIMIT_DELAY_SECONDS = int(
    os.getenv("NOTIFICATION_RATE_LIMIT_DELAY_SECONDS", "60")
)
# Retention in days (0 keeps that kind of row forever); pending deliveries are never purged.
NOTIFICATION_ATTEMPT_RETENTION_DAYS = int(
    os.getenv("NOTIFICATION_ATTEMPT_RETENTION_DAYS", "30")
)
NOTIFICATION_DELIVERY_RETENTION_DAYS = int(
    os.getenv("NOTIFICATION_DELIVERY_RETENTION_DAYS", "90")
)
NOTIFICATION_FAILED_RETENTION_DAYS = int(
    os.getenv("NOTIFICATION_FAILED_RETENTION_DAYS", "180")
)

# /health/ reports "Notification Delivery" as unhealthy (overall "degraded") once this many
# dead letters were created within the window. A threshold of 0 turns the check off.
NOTIFICATION_DEAD_LETTER_HEALTH_THRESHOLD = int(
    os.getenv("NOTIFICATION_DEAD_LETTER_HEALTH_THRESHOLD", "10")
)
NOTIFICATION_DEAD_LETTER_HEALTH_WINDOW_SECONDS = int(
    os.getenv("NOTIFICATION_DEAD_LETTER_HEALTH_WINDOW_SECONDS", "3600")
)

# ── Notification outbox (see docs/NOTIFICATION_OUTBOX.md) ──
# Hand-off tries a queued notification gets before it is dead-lettered.
NOTIFICATION_OUTBOX_MAX_ATTEMPTS = int(
    os.getenv("NOTIFICATION_OUTBOX_MAX_ATTEMPTS", "5")
)
# A worker holding an outbox row for longer than this is assumed to have died.
NOTIFICATION_OUTBOX_LEASE_SECONDS = int(
    os.getenv("NOTIFICATION_OUTBOX_LEASE_SECONDS", "120")
)
# First retry delay after a failed hand-off; doubles each time, capped at one hour.
NOTIFICATION_OUTBOX_BACKOFF_SECONDS = int(
    os.getenv("NOTIFICATION_OUTBOX_BACKOFF_SECONDS", "30")
)
# Rows claimed per dispatcher batch.
NOTIFICATION_OUTBOX_BATCH_SIZE = int(os.getenv("NOTIFICATION_OUTBOX_BATCH_SIZE", "100"))

# ── Background job leases (see docs/JOB_OPERATIONS.md) ──
# A running task with no time_limit that has not finished or sent a heartbeat for this long
# is marked STUCK by the reaper. Tasks with a time_limit get that limit plus a short grace.
TASK_RUN_LEASE_SECONDS = int(os.getenv("TASK_RUN_LEASE_SECONDS", "900"))

# ── Failover for realtime and workers (see docs/DISASTER_RECOVERY.md) ──
# Dependencies whose outage makes /health/failover/ answer 503. Others only mark it degraded.
FAILOVER_CRITICAL_DEPENDENCIES = tuple(
    item.strip()
    for item in os.getenv("FAILOVER_CRITICAL_DEPENDENCIES", "database").split(",")
    if item.strip()
)
# Oldest queued run older than this makes the workers check degraded, and unavailable at the second.
FAILOVER_QUEUE_AGE_DEGRADED_SECONDS = int(
    os.getenv("FAILOVER_QUEUE_AGE_DEGRADED_SECONDS", "300")
)
FAILOVER_QUEUE_AGE_UNAVAILABLE_SECONDS = int(
    os.getenv("FAILOVER_QUEUE_AGE_UNAVAILABLE_SECONDS", "1800")
)
# STUCK runs are sent again only for tasks declared with failover_requeue=True or listed here.
# The task must be safe to run twice, and take no arguments.
FAILOVER_REQUEUE_TASKS = tuple(
    item.strip()
    for item in os.getenv("FAILOVER_REQUEUE_TASKS", "").split(",")
    if item.strip()
)
# A task that dies again and again is requeued at most this many times per window, then left to an operator.
FAILOVER_REQUEUE_MAX_ATTEMPTS = int(os.getenv("FAILOVER_REQUEUE_MAX_ATTEMPTS", "3"))
FAILOVER_REQUEUE_WINDOW_SECONDS = int(
    os.getenv("FAILOVER_REQUEUE_WINDOW_SECONDS", "3600")
)

# ── Resumable data exports (see docs/DATA_EXPORTS.md) ──
# Where export files are written. Must be a private directory that is not served publicly, and
# shared between the web and worker hosts when they are different machines.
EXPORT_ROOT = os.getenv("EXPORT_ROOT", str(BASE_DIR / "export_files"))
# Rows read and written per step; this is what bounds memory use.
EXPORT_CHUNK_ROWS = int(os.getenv("EXPORT_CHUNK_ROWS", "1000"))
# Tries a job gets (a worker that dies counts as a try) before it is marked failed.
EXPORT_MAX_ATTEMPTS = int(os.getenv("EXPORT_MAX_ATTEMPTS", "3"))
# A running job with no heartbeat for this long is assumed to have lost its worker.
EXPORT_LEASE_SECONDS = int(os.getenv("EXPORT_LEASE_SECONDS", "300"))
# Largest export file, in bytes; a bigger export fails instead of filling the disk.
EXPORT_MAX_BYTES = int(os.getenv("EXPORT_MAX_BYTES", str(512 * 1024 * 1024)))
# How long a finished export can be downloaded before it is deleted.
EXPORT_TTL_HOURS = int(os.getenv("EXPORT_TTL_HOURS", "24"))
# Exports a user can have queued or running at once.
EXPORT_MAX_ACTIVE_PER_USER = int(os.getenv("EXPORT_MAX_ACTIVE_PER_USER", "2"))
# Default batch size for direct streaming queryset exports (.iterator(chunk_size=...)).
STREAMING_EXPORT_CHUNK_SIZE = int(os.getenv("STREAMING_EXPORT_CHUNK_SIZE", "1000"))

# ──────────────────────────────────────────
# Certificate Signing (Ed25519)
# ──────────────────────────────────────────
CERT_SIGNING_PRIVATE_KEY_PEM = os.getenv("CERT_SIGNING_PRIVATE_KEY_PEM", "")
CERT_SIGNING_PUBLIC_KEY_PEM = os.getenv("CERT_SIGNING_PUBLIC_KEY_PEM", "")

# ── Test Environment Settings ──────────────────────────────────────────────
TESTING = ("test" in sys.argv) or any("pytest" in arg for arg in sys.argv)
SILENCED_SYSTEM_CHECKS = ["perf.E001", "fields.E336"]
if TESTING:
    CELERY_TASK_ALWAYS_EAGER = True
    CELERY_TASK_EAGER_PROPAGATES = True

# ──────────────────────────────────────────
# Celery Beat Schedule Configuration
# ──────────────────────────────────────────
from celery.schedules import crontab

CELERY_BEAT_SCHEDULE = {
    "cleanup-expired-sessions": {
        "task": "apps.accounts.tasks.cleanup_expired_sessions",
        "schedule": 300.0,
    },
    "recover-stale-notification-deliveries": {
        "task": "apps.notifications.tasks.recover_stale_deliveries",
        "schedule": 300.0,
    },
    "dispatch-notification-outbox": {
        "task": "apps.notifications.tasks.dispatch_notification_outbox",
        "schedule": 30.0,
    },
    "purge-notification-ledger": {
        "task": "apps.notifications.tasks.purge_notification_ledger_task",
        "schedule": crontab(minute=30, hour=3),
    },
    "process-scheduled-account-deletions": {
        "task": "apps.accounts.tasks.process_scheduled_account_deletions",
        "schedule": crontab(minute=15),
    },
    "sweep-data-exports": {
        "task": "data_exports.sweep_exports",
        "schedule": 120.0,
    },
    "reap-stuck-task-runs": {
        "task": "monitoring.reap_stuck_task_runs",
        "schedule": 60.0,
    },
    "requeue-orphaned-task-runs": {
        "task": "monitoring.requeue_orphaned_runs",
        "schedule": 60.0,
    },
    "reap-orphan-db-connections": {
        "task": "core.reap_orphan_db_connections",
        "schedule": 60.0,
    },
    "purge-expired-notes": {
        "task": "notes.purge_expired_notes",
        "schedule": crontab(minute=15, hour=3),
    },
}

NOTE_SOFT_DELETE_RETENTION_DAYS = int(
    os.getenv("NOTE_SOFT_DELETE_RETENTION_DAYS", "30")
)

# Plugin hook sandbox (apps.plugins.sandbox). Off by default: hooks run
# in-process. When enabled, hooks run in a subprocess with the limits below;
# arguments and return values must be JSON serializable and Django is not
# configured inside the worker. This is a resource guard, not a security boundary.
PLUGIN_SANDBOX_ENABLED = os.environ.get("PLUGIN_SANDBOX_ENABLED", "").lower() in (
    "1",
    "true",
    "yes",
)
PLUGIN_SANDBOX_DEFAULT_LIMITS = {
    "timeout_seconds": 5,
    "cpu_seconds": 5,
    "memory_mb": 512,
}
# Per-plugin overrides, e.g. {"github_stats": {"timeout_seconds": 2, "memory_mb": 128}}
PLUGIN_SANDBOX_LIMITS = {}
PLUGIN_SANDBOX_CIRCUIT_THRESHOLD = 3  # consecutive violations before disabling
PLUGIN_SANDBOX_CIRCUIT_COOLDOWN = 300  # seconds before a trial run is allowed

# Auto-routing confidence threshold (apps.issue_routing.services.router).
# A prediction scoring below this is logged and left unassigned for manual
# triage instead of being auto-assigned. Trade-off: a higher threshold means
# fewer wrong auto-assignments but more issues waiting for a human; a lower
# one routes more automatically at the risk of mis-routing. The default of
# 0.0 keeps the previous behaviour (always assign the top match).
ISSUE_ROUTING_CONFIDENCE_THRESHOLD = float(
    os.environ.get("ISSUE_ROUTING_CONFIDENCE_THRESHOLD", "0.0")
)
