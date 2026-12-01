# Content Security Policy (CSP) & Report-Only Architecture

The comprehensive architecture and operational guide for Content Security Policy, environment-controlled report-only mode, and safe report sanitization is located in:

👉 **[docs/security/CONTENT_SECURITY_POLICY.md](security/CONTENT_SECURITY_POLICY.md)**

### Highlights
- **Environment Control**: Toggle between report-only and enforcement modes via `CSP_REPORT_ONLY=true|false`.
- **Dual Policy Support**: Enforce a stable baseline while testing candidate rules via `CONTENT_SECURITY_POLICY_REPORT_ONLY`.
- **Safe Reporting Endpoint**: `/api/security/csp-report/` completely strips query parameters, tokens, URL fragments, cookies, and client IP addresses before recording.
- **Observability**: Prometheus metrics (`csp_violations_total`) and admin summary dashboard endpoint (`/api/security/csp-reports/summary/`).
