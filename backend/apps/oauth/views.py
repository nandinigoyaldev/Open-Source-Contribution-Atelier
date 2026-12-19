import base64
import hashlib
import logging
import secrets
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import permissions, status, views, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import OAuthAuthorizationCode, OAuthClient, OAuthToken
from .oidc import generate_id_token, get_jwks
from .serializers import (
    AuthorizeRequestSerializer,
    OAuthClientSerializer,
    OAuthTokenSerializer,
    TokenIntrospectionSerializer,
    TokenRequestSerializer,
    TokenRevocationSerializer,
)

logger = logging.getLogger(__name__)

# A client that retries or fires parallel refreshes with the same refresh token
# inside this window gets the already-issued successor back instead of being
# treated as a replay attack (cf. OAuth 2.0 Security BCP, section 4.14).
REFRESH_REUSE_GRACE_SECONDS = 10

# django-stubs is not installed, so type-checkers cannot see model managers or
# field values; these Any aliases keep the rotation code free of false errors.
_TOKENS: Any = getattr(OAuthToken, "objects")
_atomic: Any = transaction.atomic


def _invalid_grant(description: str) -> Response:
    return Response(
        {"error": "invalid_grant", "error_description": description}, status=400
    )


def _token_response(token: Any, id_token: str = "") -> Response:
    payload = {
        "access_token": token.access_token,
        "token_type": "Bearer",
        "expires_in": max(
            int((token.access_token_expires_at - timezone.now()).total_seconds()), 0
        ),
        "refresh_token": token.refresh_token,
        "scope": token.scope,
    }
    if id_token:
        payload["id_token"] = id_token
    return Response(payload, status=200)


def _id_token_for(token: Any) -> str:
    if token.user and "openid" in token.scope.split():
        issuer = getattr(settings, "OIDC_ISSUER", "http://localhost:8000")
        return generate_id_token(
            user=token.user,
            client_id=token.client.client_id,
            scope=token.scope,
            issuer=issuer,
        )
    return ""


def _rotate_refresh_token(rt_str: str) -> Response:
    """Rotate a refresh token so that exactly one concurrent caller wins.

    The claim is a single conditional UPDATE (``rotated_at IS NULL`` and not
    revoked/expired). The database serialises writers on that row, so on both
    PostgreSQL and SQLite only one caller sees ``rows == 1``; there is no
    read-then-write gap to race through. The claim and the creation of the
    successor commit together, so a crash cannot leave a revoked token without
    a replacement.

    Losers are classified by re-reading the row after the winner committed:
    inside the grace window they receive the winner's successor (idempotent
    retry); outside it, presenting an already-rotated token is treated as
    token theft and the whole family is revoked.
    """
    now = timezone.now()
    with _atomic():
        claimed = (
            _TOKENS.filter(
                refresh_token=rt_str, is_revoked=False, rotated_at__isnull=True
            )
            .filter(
                Q(refresh_token_expires_at__isnull=True)
                | Q(refresh_token_expires_at__gt=now)
            )
            .update(is_revoked=True, rotated_at=now)
        )

        if claimed:
            old_token = _TOKENS.select_related("client", "user").get(
                refresh_token=rt_str
            )
            new_token = _TOKENS.create(
                client=old_token.client,
                user=old_token.user,
                access_token=f"at_{secrets.token_urlsafe(32)}",
                refresh_token=f"rt_{secrets.token_urlsafe(32)}",
                scope=old_token.scope,
                access_token_expires_at=now + timedelta(hours=1),
                refresh_token_expires_at=now + timedelta(days=30),
                family_id=old_token.family_id,
            )
            old_token.replaced_by = new_token
            old_token.save(update_fields=["replaced_by"])
            logger.info(
                "oauth refresh token rotated",
                extra={
                    "client_id": old_token.client.client_id,
                    "user_id": old_token.user_id,
                    "family_id": str(old_token.family_id),
                    "token_pk": old_token.pk,
                },
            )
            return _token_response(new_token, _id_token_for(new_token))

        try:
            old_token = _TOKENS.select_related("client", "user").get(
                refresh_token=rt_str
            )
        except ObjectDoesNotExist:
            return _invalid_grant("Invalid refresh token")

        if old_token.rotated_at is None:
            # Revoked explicitly or expired, not rotated.
            return _invalid_grant("Refresh token is expired or revoked")

        successor = old_token.replaced_by
        within_grace = (now - old_token.rotated_at) <= timedelta(
            seconds=REFRESH_REUSE_GRACE_SECONDS
        )
        if within_grace and successor is not None and not successor.is_revoked:
            logger.info(
                "oauth refresh token reuse within grace window",
                extra={
                    "client_id": old_token.client.client_id,
                    "user_id": old_token.user_id,
                    "family_id": str(old_token.family_id),
                    "token_pk": old_token.pk,
                },
            )
            successor = _TOKENS.select_related("client", "user").get(pk=successor.pk)
            return _token_response(successor, _id_token_for(successor))

        if old_token.family_id is not None:
            revoked = _TOKENS.filter(
                family_id=old_token.family_id, is_revoked=False
            ).update(is_revoked=True)
        else:
            revoked = 0
        logger.warning(
            "oauth refresh token replay detected, token family revoked",
            extra={
                "client_id": old_token.client.client_id,
                "user_id": old_token.user_id,
                "family_id": str(old_token.family_id),
                "token_pk": old_token.pk,
                "revoked_count": revoked,
            },
        )
        return _invalid_grant("Refresh token is expired or revoked")


def _verify_pkce(code_verifier: str, code_challenge: str, method: str = "S256") -> bool:
    if not code_challenge:
        return True
    if not code_verifier:
        return False
    if method != "S256":
        return False
    try:
        verifier_bytes = code_verifier.encode("ascii")
    except (UnicodeEncodeError, AttributeError):
        return False
    hashed = hashlib.sha256(verifier_bytes).digest()
    calculated = base64.urlsafe_b64encode(hashed).decode("ascii").rstrip("=")
    return calculated == code_challenge.rstrip("=")


class AuthorizationView(views.APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        serializer = AuthorizeRequestSerializer(data=request.query_params)
        if not serializer.is_valid():
            first_err = next(iter(serializer.errors.values()))
            err_msg = (
                first_err[0]
                if isinstance(first_err, list) and first_err
                else str(first_err)
            )
            return Response(
                {
                    "error": "invalid_request",
                    "error_description": err_msg,
                    **serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        data = serializer.validated_data

        try:
            client = OAuthClient.objects.get(
                client_id=data["client_id"], is_active=True
            )
        except OAuthClient.DoesNotExist:
            return Response(
                {"error": "invalid_client"}, status=status.HTTP_400_BAD_REQUEST
            )

        if data["redirect_uri"] not in client.redirect_uris:
            return Response(
                {"error": "invalid_redirect_uri"}, status=status.HTTP_400_BAD_REQUEST
            )

        if client.client_type == OAuthClient.ClientType.PUBLIC and not data.get(
            "code_challenge"
        ):
            return Response(
                {
                    "error": "invalid_request",
                    "error_description": "PKCE code_challenge is required for public clients",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        return Response(
            {
                "client_id": client.client_id,
                "client_name": client.name,
                "redirect_uri": data["redirect_uri"],
                "requested_scopes": data["scope"].split(),
                "state": data.get("state", ""),
                "code_challenge": data.get("code_challenge", ""),
                "code_challenge_method": data.get("code_challenge_method", "S256"),
                "nonce": data.get("nonce", ""),
            }
        )

    def post(self, request):
        serializer = AuthorizeRequestSerializer(data=request.data)
        if not serializer.is_valid():
            first_err = next(iter(serializer.errors.values()))
            err_msg = (
                first_err[0]
                if isinstance(first_err, list) and first_err
                else str(first_err)
            )
            return Response(
                {
                    "error": "invalid_request",
                    "error_description": err_msg,
                    **serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        data = serializer.validated_data

        user_action = request.data.get("action", "grant")
        state = data.get("state", "")
        redirect_uri = data["redirect_uri"]

        if user_action == "deny":
            delimiter = "&" if "?" in redirect_uri else "?"
            return Response(
                {
                    "redirect_url": f"{redirect_uri}{delimiter}error=access_denied&state={state}"
                }
            )

        try:
            client = OAuthClient.objects.get(
                client_id=data["client_id"], is_active=True
            )
        except OAuthClient.DoesNotExist:
            return Response(
                {"error": "invalid_client"}, status=status.HTTP_400_BAD_REQUEST
            )

        if redirect_uri not in client.redirect_uris:
            return Response(
                {"error": "invalid_redirect_uri"}, status=status.HTTP_400_BAD_REQUEST
            )

        if client.client_type == OAuthClient.ClientType.PUBLIC and not data.get(
            "code_challenge"
        ):
            return Response(
                {
                    "error": "invalid_request",
                    "error_description": "PKCE code_challenge is required for public clients",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        code_str = f"authcode_{secrets.token_urlsafe(32)}"
        expires_at = timezone.now() + timedelta(minutes=10)

        auth_code = OAuthAuthorizationCode.objects.create(
            client=client,
            user=request.user,
            code=code_str,
            redirect_uri=redirect_uri,
            scope=data.get("scope", "openid profile email"),
            code_challenge=data.get("code_challenge", ""),
            code_challenge_method=data.get("code_challenge_method", "S256"),
            nonce=data.get("nonce", ""),
            expires_at=expires_at,
        )

        delimiter = "&" if "?" in redirect_uri else "?"
        redirect_url = f"{redirect_uri}{delimiter}code={auth_code.code}"
        if state:
            redirect_url += f"&state={state}"

        return Response(
            {
                "code": auth_code.code,
                "redirect_url": redirect_url,
            },
            status=status.HTTP_201_CREATED,
        )


class TokenView(views.APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = TokenRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        grant_type = data["grant_type"]

        if grant_type == "authorization_code":
            code_str = data.get("code")
            if not code_str:
                return Response(
                    {"error": "invalid_request", "error_description": "Missing code"},
                    status=400,
                )

            try:
                auth_code = OAuthAuthorizationCode.objects.select_related(
                    "client", "user"
                ).get(code=code_str)
            except OAuthAuthorizationCode.DoesNotExist:
                return Response(
                    {"error": "invalid_grant", "error_description": "Invalid code"},
                    status=400,
                )

            if not auth_code.is_valid():
                return Response(
                    {
                        "error": "invalid_grant",
                        "error_description": "Expired or used code",
                    },
                    status=400,
                )

            # Check client matching if client_id is passed
            req_client_id = data.get("client_id")
            if req_client_id and req_client_id != auth_code.client.client_id:
                return Response(
                    {
                        "error": "invalid_client",
                        "error_description": "Client ID mismatch",
                    },
                    status=400,
                )

            # Check client authentication for confidential clients
            if auth_code.client.client_type == OAuthClient.ClientType.CONFIDENTIAL:
                client_secret = data.get("client_secret")
                if not client_secret or not auth_code.client.check_client_secret(
                    client_secret
                ):
                    return Response({"error": "invalid_client"}, status=401)

            # Check PKCE
            is_public_client = (
                auth_code.client.client_type == OAuthClient.ClientType.PUBLIC
            )
            code_verifier = data.get("code_verifier", "")

            if is_public_client:
                if not code_verifier:
                    return Response(
                        {
                            "error": "invalid_grant",
                            "error_description": "Code verifier is required for public clients",
                        },
                        status=400,
                    )
                if not auth_code.code_challenge:
                    return Response(
                        {
                            "error": "invalid_grant",
                            "error_description": "PKCE code_challenge is required for public clients",
                        },
                        status=400,
                    )
                if auth_code.code_challenge_method != "S256":
                    return Response(
                        {
                            "error": "invalid_grant",
                            "error_description": "Unsupported code_challenge_method. Only 'S256' is supported.",
                        },
                        status=400,
                    )
                if not _verify_pkce(
                    code_verifier,
                    auth_code.code_challenge,
                    auth_code.code_challenge_method,
                ):
                    return Response(
                        {
                            "error": "invalid_grant",
                            "error_description": "PKCE verification failed",
                        },
                        status=400,
                    )
            elif auth_code.code_challenge:
                # Confidential client that provided a code_challenge
                if not code_verifier or not _verify_pkce(
                    code_verifier,
                    auth_code.code_challenge,
                    auth_code.code_challenge_method,
                ):
                    return Response(
                        {
                            "error": "invalid_grant",
                            "error_description": "PKCE verification failed",
                        },
                        status=400,
                    )

            auth_code.is_used = True
            auth_code.save()

            access_token = f"at_{secrets.token_urlsafe(32)}"
            refresh_token = f"rt_{secrets.token_urlsafe(32)}"
            now = timezone.now()
            at_expires = now + timedelta(hours=1)
            rt_expires = now + timedelta(days=30)

            token_obj = OAuthToken.objects.create(
                client=auth_code.client,
                user=auth_code.user,
                access_token=access_token,
                refresh_token=refresh_token,
                scope=auth_code.scope,
                access_token_expires_at=at_expires,
                refresh_token_expires_at=rt_expires,
            )

            res_payload = {
                "access_token": token_obj.access_token,
                "token_type": "Bearer",
                "expires_in": 3600,
                "refresh_token": token_obj.refresh_token,
                "scope": token_obj.scope,
            }

            if "openid" in auth_code.scope.split():
                issuer = getattr(settings, "OIDC_ISSUER", "http://localhost:8000")
                res_payload["id_token"] = generate_id_token(
                    user=auth_code.user,
                    client_id=auth_code.client.client_id,
                    scope=auth_code.scope,
                    nonce=auth_code.nonce,
                    issuer=issuer,
                )

            return Response(res_payload, status=200)

        elif grant_type == "client_credentials":
            client_id = data.get("client_id")
            client_secret = data.get("client_secret")
            if not client_id or not client_secret:
                return Response({"error": "invalid_client"}, status=401)

            try:
                client = OAuthClient.objects.get(client_id=client_id, is_active=True)
            except OAuthClient.DoesNotExist:
                return Response({"error": "invalid_client"}, status=401)

            if not client.check_client_secret(client_secret):
                return Response({"error": "invalid_client"}, status=401)

            scope = data.get("scope") or " ".join(client.allowed_scopes)
            access_token = f"at_cc_{secrets.token_urlsafe(32)}"
            at_expires = timezone.now() + timedelta(hours=1)

            token_obj = OAuthToken.objects.create(
                client=client,
                user=None,
                access_token=access_token,
                scope=scope,
                access_token_expires_at=at_expires,
            )

            return Response(
                {
                    "access_token": token_obj.access_token,
                    "token_type": "Bearer",
                    "expires_in": 3600,
                    "scope": token_obj.scope,
                },
                status=200,
            )

        elif grant_type == "refresh_token":
            rt_str = data.get("refresh_token")
            if not rt_str:
                return Response(
                    {
                        "error": "invalid_request",
                        "error_description": "Missing refresh_token",
                    },
                    status=400,
                )

            return _rotate_refresh_token(rt_str)

        return Response({"error": "unsupported_grant_type"}, status=400)


class OpenIDConfigView(views.APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        issuer = getattr(settings, "OIDC_ISSUER", "http://localhost:8000")
        return Response(
            {
                "issuer": issuer,
                "authorization_endpoint": f"{issuer}/oauth/authorize/",
                "token_endpoint": f"{issuer}/oauth/token/",
                "jwks_uri": f"{issuer}/.well-known/jwks.json",
                "introspection_endpoint": f"{issuer}/oauth/introspect/",
                "revocation_endpoint": f"{issuer}/oauth/revoke/",
                "response_types_supported": ["code"],
                "grant_types_supported": [
                    "authorization_code",
                    "client_credentials",
                    "refresh_token",
                ],
                "code_challenge_methods_supported": ["S256"],
                "subject_types_supported": ["public"],
                "id_token_signing_alg_values_supported": ["RS256"],
                "scopes_supported": [
                    "openid",
                    "profile",
                    "email",
                    "lesson:read",
                    "progress:read",
                    "progress:write",
                ],
                "token_endpoint_auth_methods_supported": [
                    "client_secret_post",
                    "client_secret_basic",
                    "none",
                ],
            }
        )


class JWKSView(views.APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        return Response(get_jwks())


class IntrospectionView(views.APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = TokenIntrospectionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        token_str = serializer.validated_data["token"]

        token = OAuthToken.find_by_access_token(token_str)
        if token is None:
            return Response({"active": False})
        is_valid = token.is_access_token_valid()
        return Response(
            {
                "active": is_valid,
                "client_id": token.client.client_id,
                "scope": token.scope,
                "sub": str(token.user.id) if token.user else None,
                "username": token.user.username if token.user else None,
                "exp": int(token.access_token_expires_at.timestamp()),
            }
        )


class RevocationView(views.APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = TokenRevocationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        token_str = serializer.validated_data["token"]

        from apps.core.fields import hash_token_for_lookup

        digest = hash_token_for_lookup(token_str)
        if digest:
            OAuthToken.objects.filter(access_token_hash=digest).update(is_revoked=True)
            OAuthToken.objects.filter(refresh_token_hash=digest).update(is_revoked=True)
        OAuthToken.objects.filter(access_token=token_str).update(is_revoked=True)
        OAuthToken.objects.filter(refresh_token=token_str).update(is_revoked=True)
        return Response({"status": "revoked"}, status=200)


class OAuthClientViewSet(viewsets.ModelViewSet):
    queryset = OAuthClient.objects.all()
    serializer_class = OAuthClientSerializer
    permission_classes = [permissions.IsAuthenticated]

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class UserConnectedAppsViewSet(viewsets.ViewSet):
    permission_classes = [permissions.IsAuthenticated]

    def list(self, request):
        tokens = (
            OAuthToken.objects.filter(user=request.user, is_revoked=False)
            .select_related("client")
            .order_by("-created_at")
        )
        serializer = OAuthTokenSerializer(tokens, many=True)
        return Response(serializer.data)

    @action(detail=True, methods=["post"])
    def revoke(self, request, pk=None):
        OAuthToken.objects.filter(id=pk, user=request.user).update(is_revoked=True)
        return Response({"status": "revoked"}, status=200)
