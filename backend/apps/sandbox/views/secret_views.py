"""
Secret scanning endpoints for the sandbox's simulated Git world (#3551).

* ``POST /api/sandbox/secret-scan/``: the simulated pre-receive hook. The
  sandbox sends the diff of a commit (or the files it would contain) and gets
  ``422`` with an educational warning when it contains a secret.
* ``POST /api/sandbox/filter-repo/``: runs a ``git filter-repo`` command over a
  simulated history, to practise purging a secret that was already committed.
"""

from typing import cast

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.throttling import SlidingWindowScopedThrottle

from ..services.filter_repo import (
    MAX_COMMAND_LENGTH,
    MAX_COMMITS,
    MAX_EXPRESSIONS_CHARS,
    FilterRepoError,
    simulate_filter_repo,
)
from ..services.secret_scanner import MAX_SCAN_CHARS, default_scanner
from ..verifier import SandboxVerifier

MAX_SCAN_FILES = 500
MAX_PATH_LENGTH = 255


class SecretScanRequestSerializer(serializers.Serializer):
    diff = serializers.CharField(
        required=False, trim_whitespace=False, max_length=MAX_SCAN_CHARS
    )
    files = serializers.DictField(
        child=serializers.CharField(allow_blank=True, trim_whitespace=False),
        required=False,
    )

    def validate_files(self, value):
        if len(value) > MAX_SCAN_FILES:
            raise serializers.ValidationError(
                f"Send at most {MAX_SCAN_FILES} files at once."
            )
        if any(len(path) > MAX_PATH_LENGTH for path in value):
            raise serializers.ValidationError(
                f"Paths are limited to {MAX_PATH_LENGTH} characters."
            )
        if sum(len(content) for content in value.values()) > MAX_SCAN_CHARS:
            raise serializers.ValidationError(
                f"The files are larger than {MAX_SCAN_CHARS} characters in total."
            )
        return value

    def validate(self, attrs):
        if ("diff" in attrs) == ("files" in attrs):
            raise serializers.ValidationError(
                "Send either 'diff' (a unified diff) or 'files' (path to content)."
            )
        return attrs


class FilterRepoRequestSerializer(serializers.Serializer):
    command = serializers.CharField(max_length=MAX_COMMAND_LENGTH)
    commits = serializers.ListField(
        child=serializers.DictField(), min_length=1, max_length=MAX_COMMITS
    )
    expressions = serializers.CharField(
        required=False,
        allow_blank=True,
        trim_whitespace=False,
        max_length=MAX_EXPRESSIONS_CHARS,
    )


class SecretScanView(APIView):
    """Simulated pre-receive hook: refuse a commit that contains secrets."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [SlidingWindowScopedThrottle]
    throttle_scope = "sandbox_git_tools"

    @extend_schema(
        request=SecretScanRequestSerializer,
        responses={200: OpenApiTypes.OBJECT, 422: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        serializer = SecretScanRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = cast(dict, serializer.validated_data)

        if "diff" in data:
            body = SandboxVerifier.scan_commit(data["diff"])
        else:
            report = default_scanner.scan_files(data["files"])
            body = {"accepted": not report.blocked, **report.as_dict()}

        return Response(
            body,
            status=(
                status.HTTP_200_OK
                if body["accepted"]
                else status.HTTP_422_UNPROCESSABLE_ENTITY
            ),
        )


class FilterRepoSimulatorView(APIView):
    """Run ``git filter-repo`` over a simulated history."""

    permission_classes = [permissions.IsAuthenticated]
    throttle_classes = [SlidingWindowScopedThrottle]
    throttle_scope = "sandbox_git_tools"

    @extend_schema(
        request=FilterRepoRequestSerializer,
        responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
    )
    def post(self, request):
        serializer = FilterRepoRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = cast(dict, serializer.validated_data)

        try:
            result = simulate_filter_repo(
                data["commits"], data["command"], data.get("expressions")
            )
        except FilterRepoError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result, status=status.HTTP_200_OK)
