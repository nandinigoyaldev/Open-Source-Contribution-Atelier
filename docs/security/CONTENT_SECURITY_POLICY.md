# Content Security Policy (CSP) & Report-Only Architecture

This document describes the configuration, environment-controlled report-only mode, safe report ingestion, privacy protections, and observability metrics for Content Security Policy in Atelier.

---

## 1. Overview & Baseline Policy

Atelier enforces a defense-in-depth Content Security Policy to mitigate cross-site scripting (XSS), data exfiltration, clickjacking, and unauthorized third-party script injection.

### Configured Directives (`CONTENT_SECURITY_POLICY`)

```http
default-src 'self';
script-src 'self' https://cdn.jsdelivr.net;
style-src 'self' https://cdn.jsdelivr.net https://fonts.googleapis.com;
img-src 'self' data: blob: https://*.amazonaws.com;
connect-src 'self' wss://localhost:* wss://*.vercel.app;
font-src 'self' https://cdn.jsdelivr.net https://fonts.gstatic.com;
frame-ancestors 'none';
base-uri 'self';
form-action 'self';
report-uri /api/security/csp-report/;
report-to csp-endpoint;
```

---

## 2. Environment-Controlled Report-Only Mode

To safely audit and iterate on security policies without risking production regressions or broken user experiences, Atelier provides an environment-controlled report-only mode.

### 2.1 Configuration Variables

| Environment Variable | Default | Purpose |
| :--- | :--- | :--- |
| `CSP_REPORT_ONLY` | `false` | When `true`, emits `Content-Security-Policy-Report-Only` instead of blocking requests. |
| `CSP_REPORT_URI` | `/api/security/csp-report/` | The URI where browsers deliver CSP violation reports. |
| `CSP_REPORT_TO_GROUP` | `csp-endpoint` | Group identifier for modern browser `Reporting-Endpoints`. |
| `CONTENT_SECURITY_POLICY_REPORT_ONLY` | `""` | Optional standalone report-only policy (defaults to `CONTENT_SECURITY_POLICY` when empty). |

### 2.2 Execution Modes

```
                       ┌─────────────────────────┐
                       │  Incoming HTTP Request  │
                       └────────────┬────────────┘
                                    │
                       ┌────────────▼────────────┐
                       │ CSP_REPORT_ONLY == true?│
                       └──────┬───────────┬──────┘
                              │           │
                    YES       │           │ NO
           ┌──────────────────▼──┐     ┌──▼──────────────────┐
           │ Emit:               │     │ Emit:               │
           │ Content-Security-   │     │ Content-Security-   │
           │ Policy-Report-Only  │     │ Policy (enforcing)  │
           └─────────────────────┘     └──────────┬──────────┘
                                                  │
                                       ┌──────────▼──────────┐
                                       │ custom report-only  │
                                       │ policy configured?  │
                                       └──────────┬──────────┘
                                                  │ (concurrent evaluation)
                                       ┌──────────▼──────────┐
                                       │ Also emit:          │
                                       │ Content-Security-   │
                                       │ Policy-Report-Only  │
                                       └─────────────────────┘
```

1. **Report-Only Mode (`CSP_REPORT_ONLY=true`)**:
   - The browser evaluates directives and logs violations to the console and reporting endpoint, but does **not** block script execution or resource loading.
   - Emits header: `Content-Security-Policy-Report-Only: <policy>; report-uri /api/security/csp-report/; report-to csp-endpoint;`
   - Emits header: `Reporting-Endpoints: csp-endpoint="/api/security/csp-report/"`
2. **Enforcing Mode (`CSP_REPORT_ONLY=false`)**:
   - Violations are blocked by the browser.
   - Emits header: `Content-Security-Policy: <policy>; report-uri /api/security/csp-report/; report-to csp-endpoint;`
3. **Dual Mode (Concurrent Enforcement + Canary Testing)**:
   - When `CONTENT_SECURITY_POLICY_REPORT_ONLY` is set alongside `CONTENT_SECURITY_POLICY`, the middleware emits **both** headers. This allows enforcing a stable baseline policy while safely trialing stricter or updated policies in report-only mode.

---

## 3. Safe Ingestion & Zero Sensitive Data Storage

> [!IMPORTANT]
> **Data Privacy Guarantee**: Browser CSP reports often include full document URLs and script snippets. Without sanitization, these can leak sensitive authentication tokens, OAuth authorization codes, session IDs, passwords, and user PII.

The `/api/security/csp-report/` endpoint implements automated data scrubbers in `backend/apps/security/csp_sanitizer.py`:

### 3.1 Sanitization Rules

1. **Query String & Fragment Stripping**:
   - All URLs (`document-uri`, `blocked-uri`, `referrer`, `source-file`) are parsed with `urlsplit`.
   - Query strings (`?token=secret&code=123`) and hash fragments (`#access_token=xyz`) are completely stripped before recording.
   - Embedded authentication credentials (`http://user:pass@host/`) are neutralized.
2. **Script Sample Redaction**:
   - Inline script snippets (`script-sample`) are capped at 40 characters and scrubbed for tokens, hex hashes, JWT structures, and email addresses.
3. **No Header or Cookie Ingestion**:
   - The reporting view explicitly disables authentication classes and ignores client cookies (`Cookie`) and authorization headers (`Authorization`).
4. **IP Anonymization**:
   - Client IP addresses are never recorded in database records, cache keys, or structured logs.
5. **Format Normalization**:
   - Accepts both legacy `application/csp-report` (dict with `csp-report` key) and modern W3C Reporting API v3 (`application/reports+json` array).

---

## 4. Observability & Monitoring

### 4.1 Prometheus Metrics
- `csp_violations_total{directive="<directive>", disposition="report|enforce"}`:
  Incremented for every valid violation received.

### 4.2 Admin Summary API
Authorized maintainers can inspect recent CSP health without accessing production servers:

```http
GET /api/security/csp-reports/summary/
Authorization: Bearer <staff_token>
```

**Response**:
```json
{
  "csp_mode": "report-only",
  "report_uri": "/api/security/csp-report/",
  "total_violations": 14,
  "violations_by_directive": {
    "script-src-elem": 10,
    "style-src": 4
  },
  "violations_by_blocked_host": {
    "cdn.example.org": 10,
    "'inline'": 4
  },
  "recent_violations": [
    {
      "directive": "script-src-elem",
      "disposition": "report",
      "blocked_host": "cdn.example.org",
      "blocked_uri": "https://cdn.example.org/tracker.js",
      "document_path": "https://atelier.dev/lessons/10",
      "timestamp": "2026-11-29T10:35:00.000Z"
    }
  ]
}
```

---

## 5. Operational Migration Playbook: Report-Only to Enforcing

Follow this standard procedure when updating CSP rules:

1. **Step 1: Set Staging/Canary to Report-Only**
   Set `CSP_REPORT_ONLY=true` in environment configuration.
2. **Step 2: Monitor Violations**
   Inspect `GET /api/security/csp-reports/summary/` and the Prometheus alert `csp_violations_total` over a 48–72 hour soaking window.
3. **Step 3: Resolve Legitimate Sources**
   If legitimate third-party assets (such as a new CDN or analytics tool) are flagged, whitelist their domain in `CONTENT_SECURITY_POLICY`.
4. **Step 4: Promote to Enforcing**
   Set `CSP_REPORT_ONLY=false` to enforce the verified policy.
