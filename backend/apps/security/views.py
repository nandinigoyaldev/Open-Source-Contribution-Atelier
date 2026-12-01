import json
import logging
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db.models import Avg, Count, Q, Sum
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from .csp_sanitizer import parse_and_sanitize_csp_report
from .models import (
    AutoFixPR,
    ProjectDependency,
    VulnerabilityItem,
    VulnerabilityReport,
    VulnerabilitySuppression,
)
from .serializers import (
    AutoFixPRSerializer,
    ProjectDependencySerializer,
    VulnerabilityItemSerializer,
    VulnerabilityReportSerializer,
    VulnerabilitySuppressionSerializer,
)


class VulnerabilityReportViewSet(viewsets.ModelViewSet):
    queryset = VulnerabilityReport.objects.all()
    serializer_class = VulnerabilityReportSerializer
    permission_classes = [permissions.AllowAny]

    @action(detail=False, methods=["post"])
    def ingest(self, request):
        """
        Ingest scan results payload (JSON summary or SARIF representation).
        """
        data = request.data
        commit_sha = data.get("commit_sha", "")
        branch = data.get("branch", "main")
        ecosystem = data.get("ecosystem", "ALL")
        matches = data.get("matches", [])

        crit, high, med, low = 0, 0, 0, 0
        report = VulnerabilityReport.objects.create(
            commit_sha=commit_sha,
            branch=branch,
            ecosystem=ecosystem,
            summary_json=data.get("summary", {}),
        )

        for match in matches:
            sev = str(match.get("severity", "LOW")).upper()
            if sev == "CRITICAL":
                crit += 1
            elif sev == "HIGH":
                high += 1
            elif sev == "MEDIUM":
                med += 1
            else:
                low += 1

            VulnerabilityItem.objects.create(
                report=report,
                cve_id=match.get("cve_id", "CVE-UNKNOWN"),
                package_name=match.get("package_name", "unknown"),
                installed_version=match.get("installed_version", "0.0.0"),
                fixed_version=match.get("fixed_version", ""),
                severity=sev if sev in ["CRITICAL", "HIGH", "MEDIUM", "LOW"] else "LOW",
                ecosystem=match.get("ecosystem", "python"),
                title=match.get("title", ""),
                description=match.get("description", ""),
                status="OPEN",
            )

        report.total_vulnerabilities = len(matches)
        report.critical_count = crit
        report.high_count = high
        report.medium_count = med
        report.low_count = low
        report.save()

        return Response(
            VulnerabilityReportSerializer(report).data, status=status.HTTP_201_CREATED
        )


class VulnerabilityItemViewSet(viewsets.ModelViewSet):
    queryset = VulnerabilityItem.objects.all()
    serializer_class = VulnerabilityItemSerializer
    permission_classes = [permissions.AllowAny]

    def get_queryset(self):
        qs = super().get_queryset()
        severity = self.request.query_params.get("severity")
        ecosystem = self.request.query_params.get("ecosystem")
        status_param = self.request.query_params.get("status")
        search = self.request.query_params.get("search")

        if severity:
            qs = qs.filter(severity=severity.upper())
        if ecosystem:
            qs = qs.filter(ecosystem=ecosystem.lower())
        if status_param:
            qs = qs.filter(status=status_param.upper())
        if search:
            qs = qs.filter(
                Q(cve_id__icontains=search)
                | Q(package_name__icontains=search)
                | Q(title__icontains=search)
            )

        return qs


class VulnerabilitySuppressionViewSet(viewsets.ModelViewSet):
    queryset = VulnerabilitySuppression.objects.all()
    serializer_class = VulnerabilitySuppressionSerializer
    permission_classes = [permissions.AllowAny]


class AutoFixPRViewSet(viewsets.ModelViewSet):
    queryset = AutoFixPR.objects.all()
    serializer_class = AutoFixPRSerializer
    permission_classes = [permissions.AllowAny]


class ProjectDependencyViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = ProjectDependency.objects.all()
    serializer_class = ProjectDependencySerializer
    permission_classes = [permissions.IsAuthenticated]


class VulnerabilitySummaryView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        latest_report = VulnerabilityReport.objects.first()

        total = VulnerabilityItem.objects.count()
        critical = VulnerabilityItem.objects.filter(severity="CRITICAL").count()
        high = VulnerabilityItem.objects.filter(severity="HIGH").count()
        medium = VulnerabilityItem.objects.filter(severity="MEDIUM").count()
        low = VulnerabilityItem.objects.filter(severity="LOW").count()

        open_count = VulnerabilityItem.objects.filter(status="OPEN").count()
        suppressed_count = VulnerabilityItem.objects.filter(status="SUPPRESSED").count()
        resolved_count = VulnerabilityItem.objects.filter(status="RESOLVED").count()
        active_autofix_prs = AutoFixPR.objects.filter(status="OPEN").count()

        # 14-day history trend
        trend = []
        now = timezone.now()
        for i in range(13, -1, -1):
            date_val = (now - timedelta(days=i)).date()
            reports_on_date = VulnerabilityReport.objects.filter(
                scan_date__date=date_val
            )
            c_cnt = reports_on_date.aggregate(s=Sum("critical_count"))["s"] or 0
            h_cnt = reports_on_date.aggregate(s=Sum("high_count"))["s"] or 0
            m_cnt = reports_on_date.aggregate(s=Sum("medium_count"))["s"] or 0
            l_cnt = reports_on_date.aggregate(s=Sum("low_count"))["s"] or 0

            trend.append(
                {
                    "date": date_val.strftime("%b %d"),
                    "critical": c_cnt,
                    "high": h_cnt,
                    "medium": m_cnt,
                    "low": l_cnt,
                    "total": c_cnt + h_cnt + m_cnt + l_cnt,
                }
            )

        suppressions = VulnerabilitySuppression.objects.all()
        suppression_data = VulnerabilitySuppressionSerializer(
            suppressions, many=True
        ).data

        return Response(
            {
                "latest_scan": (
                    VulnerabilityReportSerializer(latest_report).data
                    if latest_report
                    else None
                ),
                "metrics": {
                    "total": total,
                    "critical": critical,
                    "high": high,
                    "medium": medium,
                    "low": low,
                    "open": open_count,
                    "suppressed": suppressed_count,
                    "resolved": resolved_count,
                    "active_autofix_prs": active_autofix_prs,
                },
                "dependencies": {
                    "total_vulnerable": ProjectDependency.objects.filter(
                        days_vulnerable__gt=0
                    ).count(),
                    "avg_decay_rate": ProjectDependency.objects.aggregate(
                        a=Avg("decay_rate")
                    )["a"]
                    or 0,
                    "avg_security_score": ProjectDependency.objects.aggregate(
                        a=Avg("security_score")
                    )["a"]
                    or 100,
                },
                "trend": trend,
                "suppressions": suppression_data,
            }
        )


logger = logging.getLogger(__name__)

# Prometheus metrics setup (safe duplicate registration handling)
try:
    from prometheus_client import Counter

    CSP_VIOLATIONS_TOTAL = Counter(
        "csp_violations_total",
        "Total Content Security Policy violation reports received",
        ["directive", "disposition"],
    )
except Exception:
    CSP_VIOLATIONS_TOTAL = None


@method_decorator(csrf_exempt, name="dispatch")
class CSPReportView(APIView):
    """
    Receives and safely processes Content Security Policy (CSP) violation reports.
    Sanitizes all URLs to strip query parameters, fragments, authentication tokens,
    and PII before recording metrics and aggregate statistics.
    """

    permission_classes = [permissions.AllowAny]
    authentication_classes = []  # Explicitly do not authenticate or parse cookies

    def post(self, request, *args, **kwargs):
        data = request.data
        if not data and request.body:
            try:
                data = json.loads(request.body.decode("utf-8"))
            except Exception:
                data = {}

        sanitized = parse_and_sanitize_csp_report(data)
        if not sanitized or not sanitized.get("directive"):
            return Response(
                {"status": "ignored"}, status=status.HTTP_204_NO_CONTENT
            )

        directive = sanitized["directive"]
        disposition = sanitized["disposition"]
        blocked_host = sanitized["blocked_host"]
        now_iso = timezone.now().isoformat()

        # 1. Prometheus metric
        if CSP_VIOLATIONS_TOTAL:
            try:
                CSP_VIOLATIONS_TOTAL.labels(
                    directive=directive, disposition=disposition
                ).inc()
            except Exception:
                pass

        # 2. Structured log (without client IP, cookies, or auth headers)
        logger.warning(
            "CSP violation [%s]: directive '%s' blocked '%s' on '%s'",
            disposition,
            directive,
            blocked_host,
            sanitized["document_path"],
            extra={
                "csp_violation": sanitized,
            },
        )

        # 3. Update cached aggregates
        aggregates = cache.get("csp_reports_aggregate") or {}
        recent = cache.get("csp_reports_recent") or []

        agg_key = f"{directive}:{blocked_host}:{disposition}"
        if agg_key not in aggregates:
            aggregates[agg_key] = {
                "directive": directive,
                "blocked_host": blocked_host,
                "disposition": disposition,
                "count": 0,
                "first_seen": now_iso,
                "last_seen": now_iso,
                "sample_document_path": sanitized["document_path"],
            }
        aggregates[agg_key]["count"] += 1
        aggregates[agg_key]["last_seen"] = now_iso

        recent.append({**sanitized, "timestamp": now_iso})
        # Bounded ring buffer of last 100 reports
        recent = recent[-100:]

        cache.set("csp_reports_aggregate", aggregates, timeout=86400)
        cache.set("csp_reports_recent", recent, timeout=86400)

        return Response(status=status.HTTP_204_NO_CONTENT)


class CSPSummaryView(APIView):
    """
    Exposes aggregated, sanitized CSP violation metrics and configuration mode
    for security administrators and monitoring dashboards.
    """

    permission_classes = [permissions.IsAdminUser]

    def get(self, request):
        aggregates = cache.get("csp_reports_aggregate") or {}
        recent = cache.get("csp_reports_recent") or []

        by_directive: dict[str, int] = {}
        by_host: dict[str, int] = {}
        total_violations = 0

        for item in aggregates.values():
            cnt = item["count"]
            total_violations += cnt
            d = item["directive"]
            h = item["blocked_host"]
            by_directive[d] = by_directive.get(d, 0) + cnt
            by_host[h] = by_host.get(h, 0) + cnt

        return Response(
            {
                "csp_mode": (
                    "report-only"
                    if getattr(settings, "CSP_REPORT_ONLY", False)
                    else "enforcing"
                ),
                "report_uri": getattr(
                    settings, "CSP_REPORT_URI", "/api/security/csp-report/"
                ),
                "total_violations": total_violations,
                "violations_by_directive": by_directive,
                "violations_by_blocked_host": by_host,
                "aggregated_violations": list(aggregates.values()),
                "recent_violations": recent[-20:],
            },
            status=status.HTTP_200_OK,
        )
