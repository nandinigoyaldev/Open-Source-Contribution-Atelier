"""
Fine-grained field-level encryption using AES-256-GCM envelope encryption,
HKDF key derivation, and zero-downtime master key rotation.

Envelope format:
    ``env:v1:<key_version>:<salt_b64>:<iv_b64>:<tag_b64>:<ct_b64>``

Legacy ``enc:<b64(nonce + ct)>`` values remain readable for seamless migration.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
from typing import Any, Optional, Tuple

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import models

logger = logging.getLogger(__name__)

ENVELOPE_PREFIX = "env:v1:"
HKDF_INFO = b"atelier-aes256gcm-envelope"
HKDF_LOOKUP_INFO = b"atelier-token-lookup-hmac"


def _parse_32_byte_key(raw_key: str) -> bytes:
    decoded = base64.urlsafe_b64decode(raw_key)
    if len(decoded) != 32:
        raise ValueError("Key must be 32 bytes.")
    return decoded


def get_encryption_keys() -> list[bytes]:
    key_setting = getattr(settings, "FIELD_ENCRYPTION_KEY", None)
    if not key_setting:
        raise ImproperlyConfigured("FIELD_ENCRYPTION_KEY must be set in settings.")

    keys = [key_setting] if isinstance(key_setting, str) else list(key_setting)

    parsed_keys = []
    for k in keys:
        try:
            parsed_keys.append(_parse_32_byte_key(k))
        except Exception as e:
            raise ImproperlyConfigured(
                f"FIELD_ENCRYPTION_KEY must be a valid base64 encoded 32-byte string: {e}"
            )
    return parsed_keys


def get_master_key_ring() -> Tuple[str, dict[str, bytes]]:
    """
    Return ``(active_version, {version: raw_32_byte_key})``.

    Supports:
      * ``settings.ENCRYPTION_MASTER_KEYS`` (dict of ``{version: b64_key}``) +
        ``settings.ENCRYPTION_MASTER_KEY_VERSION`` (default ``"v1"``).
      * ``settings.FIELD_ENCRYPTION_KEY`` (string or list of keys, newest first).
    """
    active_version = str(
        getattr(settings, "ENCRYPTION_MASTER_KEY_VERSION", "v1") or "v1"
    )
    configured_ring = getattr(settings, "ENCRYPTION_MASTER_KEYS", None)

    ring: dict[str, bytes] = {}
    if isinstance(configured_ring, dict) and configured_ring:
        for ver, raw in configured_ring.items():
            try:
                ring[str(ver)] = _parse_32_byte_key(raw)
            except Exception as e:
                raise ImproperlyConfigured(
                    f"Invalid key for version {ver!r} in ENCRYPTION_MASTER_KEYS: {e}"
                )
        if active_version not in ring:
            active_version = next(iter(ring))
        return active_version, ring

    keys = get_encryption_keys()
    for idx, key_bytes in enumerate(keys):
        ver = active_version if idx == 0 else f"legacy_{idx}"
        ring[ver] = key_bytes
    return active_version, ring


def derive_data_key(master_key: bytes, salt: bytes, info: bytes = HKDF_INFO) -> bytes:
    """Derive a 256-bit (32-byte) key from ``master_key`` and ``salt`` using HKDF-SHA256."""
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        info=info,
    )
    return hkdf.derive(master_key)


def hash_token_for_lookup(raw_token: Optional[str]) -> Optional[str]:
    """
    Compute a deterministic HMAC-SHA256 hex digest using an HKDF-derived lookup key
    for indexed O(1) DB lookups of encrypted token columns.
    """
    if not raw_token:
        return None
    _, ring = get_master_key_ring()
    primary_key = next(iter(ring.values()))
    lookup_key = derive_data_key(
        primary_key, b"atelier-token-index", info=HKDF_LOOKUP_INFO
    )
    return hmac.new(lookup_key, raw_token.encode("utf-8"), hashlib.sha256).hexdigest()


def encrypt_envelope(value: str, key_version: Optional[str] = None) -> str:
    """
    Encrypt ``value`` using AES-256-GCM with an HKDF-derived per-value key.
    Stores key_version, salt, 96-bit IV, 128-bit auth tag, and ciphertext.
    """
    if not value:
        return value

    active_version, ring = get_master_key_ring()
    target_version = key_version if key_version in ring else active_version
    master_key = ring[target_version]

    salt = os.urandom(16)
    iv = os.urandom(12)
    derived_key = derive_data_key(master_key, salt)

    aesgcm = AESGCM(derived_key)
    ct_and_tag = aesgcm.encrypt(iv, value.encode("utf-8"), None)
    ciphertext = ct_and_tag[:-16]
    tag = ct_and_tag[-16:]

    return (
        f"{ENVELOPE_PREFIX}{target_version}:"
        f"{base64.urlsafe_b64encode(salt).decode('ascii')}:"
        f"{base64.urlsafe_b64encode(iv).decode('ascii')}:"
        f"{base64.urlsafe_b64encode(tag).decode('ascii')}:"
        f"{base64.urlsafe_b64encode(ciphertext).decode('ascii')}"
    )


def decrypt_envelope(value: str) -> Tuple[str, bool]:
    """
    Decrypt an envelope-encrypted (or legacy ``enc:``) value.

    Returns ``(plaintext, needs_rotation)`` where ``needs_rotation`` is True if the
    ciphertext was encrypted with a legacy key version or legacy format.
    """
    if not value or not isinstance(value, str):
        return value, False

    if value.startswith(ENVELOPE_PREFIX):
        parts = value[len(ENVELOPE_PREFIX) :].split(":")
        if len(parts) != 5:
            return value, False

        key_version, salt_b64, iv_b64, tag_b64, ct_b64 = parts
        try:
            salt = base64.urlsafe_b64decode(salt_b64.encode("ascii"))
            iv = base64.urlsafe_b64decode(iv_b64.encode("ascii"))
            tag = base64.urlsafe_b64decode(tag_b64.encode("ascii"))
            ct = base64.urlsafe_b64decode(ct_b64.encode("ascii"))
        except Exception:
            return value, False

        active_version, ring = get_master_key_ring()
        candidates: list[tuple[str, bytes]] = []
        if key_version in ring:
            candidates.append((key_version, ring[key_version]))
        for ver, key_bytes in ring.items():
            if ver != key_version:
                candidates.append((ver, key_bytes))

        ct_and_tag = ct + tag
        for ver, master_key in candidates:
            try:
                derived_key = derive_data_key(master_key, salt)
                plaintext = AESGCM(derived_key).decrypt(iv, ct_and_tag, None)
                return plaintext.decode("utf-8"), (ver != active_version)
            except Exception:
                continue
        return value, False

    if value.startswith("enc:"):
        keys = get_encryption_keys()
        raw_value = value[4:]
        try:
            data = base64.urlsafe_b64decode(raw_value.encode("ascii"))
        except Exception:
            return value, False
        nonce, ct = data[:12], data[12:]
        for key in keys:
            try:
                plaintext = AESGCM(key).decrypt(nonce, ct, None)
                return plaintext.decode("utf-8"), True
            except Exception:
                continue
        return value, False

    # Plaintext pre-migration value
    return value, False


def encrypt_value(value: str) -> str:
    """Encrypt using AES-256-GCM + HKDF envelope encryption."""
    return encrypt_envelope(value)


def decrypt_value(value: str) -> str:
    """Decrypt envelope or legacy ``enc:`` ciphertext."""
    plaintext, _ = decrypt_envelope(value)
    return plaintext


def needs_key_rotation(raw_ciphertext: Optional[str]) -> bool:
    """Return True if ``raw_ciphertext`` was encrypted with a non-active key version."""
    if not raw_ciphertext or not isinstance(raw_ciphertext, str):
        return False
    if raw_ciphertext.startswith("enc:"):
        return True
    if raw_ciphertext.startswith(ENVELOPE_PREFIX):
        parts = raw_ciphertext[len(ENVELOPE_PREFIX) :].split(":")
        if len(parts) == 5:
            active_version, _ = get_master_key_ring()
            return parts[0] != active_version
    return False


def rotate_encrypted_value(raw_ciphertext: str) -> str:
    """Decrypt with legacy key (if needed) and re-encrypt with the current active key."""
    plaintext, _ = decrypt_envelope(raw_ciphertext)
    return encrypt_envelope(plaintext)


class EncryptedFieldMixin:
    def get_internal_type(self):
        # Always use TextField for DB storage since ciphertext is longer than plaintext
        return "TextField"

    def get_prep_value(self, value):
        value = super().get_prep_value(value)  # type: ignore[misc]
        if value is None or value == "":
            return value
        # Avoid double-encrypting if an already-enveloped ciphertext is passed
        if isinstance(value, str) and (
            value.startswith(ENVELOPE_PREFIX) or value.startswith("enc:")
        ):
            return value
        return encrypt_envelope(value)

    def from_db_value(self, value, expression, connection):
        if value is None:
            return value
        plaintext, _ = decrypt_envelope(value)
        return plaintext


class EncryptedCharField(EncryptedFieldMixin, models.CharField):
    pass


class EncryptedTextField(EncryptedFieldMixin, models.TextField):
    pass


EnvelopeEncryptedCharField = EncryptedCharField
EnvelopeEncryptedTextField = EncryptedTextField
