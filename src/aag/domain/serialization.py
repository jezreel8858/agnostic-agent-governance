"""Canonical JSON used to bind an authorization to its complete request."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

from .errors import GovernanceError


def _check_json(value: Any) -> None:
    if value is None or type(value) in (str, bool, int):
        return
    if type(value) is float and math.isfinite(value):
        return
    if type(value) is list:
        for child in value:
            _check_json(child)
        return
    if type(value) is dict and all(type(key) is str for key in value):
        for child in value.values():
            _check_json(child)
        return
    raise GovernanceError("invalid_json", "Values must be finite JSON data with string object keys.")


def canonical_json(payload: dict[str, Any]) -> str:
    """Serialize all fields, rejecting values JSON cannot represent faithfully."""
    try:
        if type(payload) is not dict:
            raise GovernanceError("invalid_json", "The canonical payload must be a JSON object.")
        _check_json(payload)
        result = json.dumps(payload, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        result.encode("utf-8")
        return result
    except (TypeError, ValueError, RecursionError, UnicodeError) as exc:
        if isinstance(exc, GovernanceError):
            raise
        raise GovernanceError("invalid_json", "The payload cannot be represented as canonical UTF-8 JSON.") from exc


def canonical_digest(payload: dict[str, Any]) -> str:
    """Return SHA-256 of the complete canonical JSON object."""
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


def json_copy(payload: dict[str, Any]) -> dict[str, Any]:
    """Make a detached JSON copy while enforcing the canonical value domain."""
    return json.loads(canonical_json(payload))
