from django.conf import settings


class ContentSecurityPolicyMiddleware:
    """
    Adds Content-Security-Policy or Content-Security-Policy-Report-Only header
    to responses, supporting environment-controlled report-only mode and
    safe violation reporting endpoints.

    The middleware preserves CSP headers that may already have been set by
    a specific view or another middleware.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def _append_reporting_directives(
        self, policy: str, report_uri: str, report_to_group: str
    ) -> str:
        """Appends report-uri and report-to directives if not already present."""
        policy = policy.strip()
        if not policy:
            return ""

        if not policy.endswith(";"):
            policy += ";"

        if report_uri and "report-uri" not in policy:
            policy += f" report-uri {report_uri};"

        if report_to_group and "report-to" not in policy:
            policy += f" report-to {report_to_group};"

        return policy

    def __call__(self, request):
        response = self.get_response(request)

        report_only = getattr(settings, "CSP_REPORT_ONLY", False)
        report_uri = getattr(settings, "CSP_REPORT_URI", "/api/security/csp-report/")
        report_to_group = getattr(settings, "CSP_REPORT_TO_GROUP", "csp-endpoint")

        base_policy = getattr(settings, "CONTENT_SECURITY_POLICY", "")
        custom_report_only_policy = getattr(
            settings, "CONTENT_SECURITY_POLICY_REPORT_ONLY", ""
        )

        # Set modern Reporting-Endpoints header if report group and URI are configured
        if report_uri and report_to_group:
            response.headers.setdefault(
                "Reporting-Endpoints",
                f'{report_to_group}="{report_uri}"',
            )

        if report_only:
            # Report-Only mode: emit Content-Security-Policy-Report-Only instead of blocking
            report_policy = custom_report_only_policy or base_policy
            if report_policy:
                report_policy_with_reporting = self._append_reporting_directives(
                    report_policy, report_uri, report_to_group
                )
                response.headers.setdefault(
                    "Content-Security-Policy-Report-Only",
                    report_policy_with_reporting,
                )
        else:
            # Enforcing mode: emit Content-Security-Policy
            if base_policy:
                enforce_policy_with_reporting = self._append_reporting_directives(
                    base_policy, report_uri, report_to_group
                )
                response.headers.setdefault(
                    "Content-Security-Policy",
                    enforce_policy_with_reporting,
                )

            # Concurrent report-only policy testing if explicitly configured
            if custom_report_only_policy:
                report_policy_with_reporting = self._append_reporting_directives(
                    custom_report_only_policy, report_uri, report_to_group
                )
                response.headers.setdefault(
                    "Content-Security-Policy-Report-Only",
                    report_policy_with_reporting,
                )

        return response
