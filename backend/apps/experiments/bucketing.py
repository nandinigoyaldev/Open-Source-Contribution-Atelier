import hashlib
from typing import Sequence


def assign_variant(
    user_id: str,
    experiment_key: str,
    variants: Sequence[str] = ("control", "treatment"),
) -> str:
    """
    Deterministically assign a user to an experiment variant using SHA-256.
    - Same (user_id, experiment_key) always yields the same variant.
    - Hashing includes experiment_key so different experiments bucket independently.
    """
    if not variants:
        raise ValueError("variants must contain at least one option")
    digest = hashlib.sha256(f"{experiment_key}:{user_id}".encode("utf-8")).digest()
    bucket = int.from_bytes(digest[:8], byteorder="big") % len(variants)
    return variants[bucket]
