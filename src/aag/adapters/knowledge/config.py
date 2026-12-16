"""Operator-owned connection settings; no model-supplied process or endpoint."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from aag.domain.errors import GovernanceError

MAX_CONFIG_BYTES = 1_048_576
CONNECTION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
DEFAULT_LIMITS = {
    "max_question_bytes": 16_384,
    "max_timeout_seconds": 300,
    "max_output_bytes": 32_768,
    "max_calls": 101,
}
_LIMIT_RANGES = {
    "max_question_bytes": (1, 65_536),
    "max_timeout_seconds": (1, 300),
    "max_output_bytes": (1024, 131_072),
    "max_calls": (1, 101),
}


def _error(message: str) -> GovernanceError:
    return GovernanceError("invalid_knowledge_config", message)


def _read(path: Path) -> dict:
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_CONFIG_BYTES + 1)
        if len(raw) > MAX_CONFIG_BYTES:
            raise _error("Local configuration exceeds 1 MiB")
        value = tomllib.loads(raw.decode("utf-8-sig"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        raise _error("Cannot read the local knowledge configuration") from exc
    return value


def _mapping(value: object, name: str) -> dict:
    if not isinstance(value, dict):
        raise _error(f"{name} must be a mapping")
    return value


def load_connection(path: Path, connection_id: str) -> dict:
    """Read only the chosen pair. Adapter-specific options are opaque here."""
    if not isinstance(connection_id, str) or not CONNECTION_ID.fullmatch(connection_id):
        raise GovernanceError("invalid_connection_id", "Use a configured connection alias")
    if not path.exists():
        raise GovernanceError("knowledge_connection_not_configured", connection_id)
    section = _mapping(_read(path).get("knowledge", {}), "knowledge")
    if set(section) - {"connections"}:
        raise _error("knowledge supports only connections")
    connections = _mapping(section.get("connections", {}), "knowledge.connections")
    if len(connections) > 32:
        raise _error("At most 32 connections")
    if connection_id not in connections:
        raise GovernanceError("knowledge_connection_not_configured", connection_id)
    connection = dict(_mapping(connections[connection_id], "connection"))
    if connection.get("enabled") is False:
        raise GovernanceError("knowledge_connection_disabled", connection_id)
    if "adapter" in connection or "sources" in connection:
        raise GovernanceError("legacy_knowledge_config", "Separate provider and catalog settings before use")
    if (connection.get("enabled", True) is not True
            or set(connection) - {"enabled", "destination_id", "provider", "catalog", "limits"}):
        raise _error("Invalid connection settings")
    if (not isinstance(connection.get("destination_id"), str)
            or not CONNECTION_ID.fullmatch(connection["destination_id"])):
        raise _error("Set a bounded destination_id")
    for key in ("provider", "catalog"):
        settings = _mapping(connection.get(key), key)
        if (not isinstance(settings.get("adapter"), str)
                or not CONNECTION_ID.fullmatch(settings["adapter"])):
            raise _error(f"Choose an explicit {key} adapter")
    supplied_limits = _mapping(connection.get("limits", {}), "limits")
    if set(supplied_limits) - DEFAULT_LIMITS.keys():
        raise _error("Unknown query budget")
    limits = {**DEFAULT_LIMITS, **supplied_limits}
    for name, (minimum, maximum) in _LIMIT_RANGES.items():
        if type(limits[name]) is not int or not minimum <= limits[name] <= maximum:
            raise _error(f"Invalid {name}")
    connection["limits"] = limits
    return connection
