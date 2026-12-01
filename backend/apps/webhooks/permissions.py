"""
Permissions for Webhooks and Internal Relays.
"""

from rest_framework import permissions

from .security import verify_relay_signature


class HasValidRelaySignature(permissions.BasePermission):
    """
    Allows access only to requests carrying a valid internal webhook relay signature.

    Verifies:
      1. HMAC-SHA256 signature in X-Atelier-Relay-Signature.
      2. Timestamp drift within ±30 seconds.
      3. Valid UUIDv4 cryptographic nonce.
      4. Idempotent, replay-safe execution via Redis SETNX with 5-minute TTL.
    """

    message = "Invalid or expired internal relay signature."

    def has_permission(self, request, view):
        result = verify_relay_signature(request)
        if not result.ok:
            self.message = f"Relay signature verification failed: {result.reason}"
            return False
        request.is_valid_relay = True
        return True
