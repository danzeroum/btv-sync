"""S5 — canonical cross-language item hash and delta compare.

Rules:
  - forbid float (TypeError/ValueError)
  - normalize strings to Unicode NFC
  - sort keys recursively
  - preserve strict distinction: 0 != None != False != ""
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from decimal import Decimal
from typing import Any


class FloatNotAllowedError(TypeError):
    """Raised when a float is found in a payload destined for canonical hashing."""


def _normalize(value: Any) -> Any:
    if isinstance(value, bool):
        return value
    if value is None:
        return None
    if isinstance(value, float):
        raise FloatNotAllowedError(
            "float is forbidden in canonical_item_hash; use int or Decimal/string"
        )
    if isinstance(value, int):
        return value
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key in sorted(value.keys(), key=lambda k: str(k)):
            if not isinstance(key, str):
                raise TypeError("canonical payload object keys must be strings")
            out[unicodedata.normalize("NFC", key)] = _normalize(value[key])
        return out
    if isinstance(value, (list, tuple)):
        return [_normalize(item) for item in value]
    if isinstance(value, (bytes, bytearray)):
        return value.hex()
    raise TypeError(f"unsupported type for canonical hashing: {type(value).__name__}")


def canonical_serialize(payload: Any) -> str:
    """Canonical JSON string: UTF-8, NFC, sorted keys, compact separators."""
    normalized = _normalize(payload)
    return json.dumps(
        normalized,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def canonical_item_hash(payload: Any, algorithm: str = "sha256") -> str:
    """Hex digest of the canonical serialization of payload."""
    data = canonical_serialize(payload).encode("utf-8")
    try:
        hasher = hashlib.new(algorithm)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"unsupported hash algorithm: {algorithm}") from exc
    hasher.update(data)
    return hasher.hexdigest()


def compare_item_delta(previous_hash: str | None, payload: Any, algorithm: str = "sha256") -> bool:
    """True when payload's canonical hash differs from previous_hash.

    A None previous_hash always reports a delta (first sighting).
    """
    if previous_hash is None:
        return True
    return canonical_item_hash(payload, algorithm=algorithm) != previous_hash
