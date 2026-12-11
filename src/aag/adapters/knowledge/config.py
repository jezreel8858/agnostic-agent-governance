"""Operator-owned connection settings; no model-supplied process or endpoint."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest

MAX_CONFIG_BYTES = 1_048_576
CONNECTION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
DEFAULT_LIMITS = {
    "max_question_bytes": 16_384,
    "max_timeout_seconds": 300,
    "max_output_bytes": 32_768,
    "max_polls": 100,
}
_LIMIT_RANGES = {
    "max_question_bytes": (1, 65_536),
    "max_timeout_seconds": (1, 300),
    "max_output_bytes": (1024, 131_072),
    "max_polls": (1, 100),
}


def _error(message: str) -> GovernanceError:
    return GovernanceError("invalid_knowledge_config", message)


def _read(path: Path) -> dict:
    try:
        with path.open("rb") as stream:
            raw = stream.read(MAX_CONFIG_BYTES + 1)
        if len(raw) > MAX_CONFIG_BYTES:
            raise _error("Local configuration exceeds 1 MiB")
        value = tomllib.loads(raw.decode("utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        raise _error("Cannot read the local knowledge configuration") from exc
    return value


def configured(path: Path) -> bool:
    """Observe configuration only; never initialize a provider or inspect credentials."""
    if not path.exists():
        return False
    section = _read(path).get("knowledge", {})
    return isinstance(section, dict) and bool(section.get("connections"))


def _mapping(value: object, name: str) -> dict:
    if not isinstance(value, dict):
        raise _error(f"{name} must be a mapping")
    return value


def _text(value: object, name: str, maximum: int = 8192) -> str:
    if (not isinstance(value, str) or not value.strip() or len(value) > maximum
            or any(ord(char) < 32 or ord(char) == 127 for char in value)):
        raise _error(f"Invalid {name}")
    return value


def _absolute(value: object, name: str, base: Path) -> str:
    path = Path(_text(value, name)).expanduser()
    return str((path if path.is_absolute() else base / path).resolve())


def load_connection(path: Path, connection_id: str) -> tuple[dict, str]:
    """Return detached effective settings and a digest, never in a public response.

    Relative local paths are resolved from the operator's config file. Secrets in
    env/headers remain confined to this adapter configuration; requests store only
    the digest and the public destination description.
    """
    if not isinstance(connection_id, str) or not CONNECTION_ID.fullmatch(connection_id):
        raise GovernanceError("invalid_connection_id", "Use a configured connection alias")
    values = _read(path)
    section = _mapping(values.get("knowledge"), "knowledge")
    if set(section) != {"connections"}:
        raise _error("knowledge supports only connections")
    connections = _mapping(section["connections"], "knowledge.connections")
    if not 1 <= len(connections) <= 32:
        raise _error("Configure 1 to 32 connections")
    if connection_id not in connections:
        raise GovernanceError("knowledge_connection_not_configured", connection_id)
    connection = dict(_mapping(connections[connection_id], "connection"))
    allowed = {
        "adapter", "transport", "command", "args", "env", "url", "headers",
        "contract_version", "package_version", "poll_interval_seconds", "limits", "sources",
    }
    if set(connection) - allowed:
        raise _error("Unknown connection field")
    if connection.get("adapter") != "notebooklm-mcp":
        raise _error("Only the explicit notebooklm-mcp adapter is implemented")
    if connection.get("contract_version") != "0.16.9":
        raise _error("The qualified tool contract is 0.16.9")
    # This is an operator declaration, not proof of the remote package version.
    package_version = connection.get("package_version")
    if not isinstance(package_version, str) or package_version not in {"0.16.9", "0.18.2"}:
        raise _error("Declare a source-inspected package version: 0.16.9 or 0.18.2")
    transport = connection.get("transport")
    if transport == "stdio":
        if set(connection) & {"url", "headers"}:
            raise _error("stdio does not accept HTTP settings")
        command = Path(_text(connection.get("command"), "command")).expanduser()
        if not command.is_absolute():
            raise _error("stdio command must identify an absolute installed executable")
        connection["command"] = str(command)
        args = connection.get("args", [])
        if (not isinstance(args, list) or len(args) > 64
                or any(not isinstance(arg, str) or len(arg) > 8192 or "\x00" in arg for arg in args)):
            raise _error("Invalid stdio arguments")
        connection["args"] = args
        env = _mapping(connection.get("env", {}), "env")
        if (len(env) > 64 or any(not isinstance(key, str)
                               or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key)
                               or not isinstance(value, str) or "\x00" in value
                               or len(value) > 8192 for key, value in env.items())):
            raise _error("Invalid stdio environment")
        connection["env"] = {**env, "NOTEBOOKLM_DISABLE_HEADLESS_REFRESH": "1"}
    elif transport == "streamable-http":
        if set(connection) & {"command", "args", "env"}:
            raise _error("HTTP does not accept process settings")
        url = _text(connection.get("url"), "url")
        try:
            parts = urlsplit(url)
            local = parts.hostname in {"localhost", "127.0.0.1", "::1"}
            valid = (bool(parts.hostname) and not parts.username and not parts.password
                     and not parts.query and not parts.fragment
                     and (parts.scheme == "https" or (parts.scheme == "http" and local)))
            _ = parts.port
        except ValueError as exc:
            raise _error("Invalid HTTP endpoint") from exc
        if not valid:
            raise _error("Use HTTPS or local HTTP, without URL credentials, query or fragment")
        headers = _mapping(connection.get("headers", {}), "headers")
        if (len(headers) > 32 or any(not isinstance(key, str) or not key.strip()
                                   or any(c in key for c in "\r\n:")
                                   or not isinstance(value, str)
                                   or any(c in value for c in "\r\n\x00")
                                   or len(value) > 8192 for key, value in headers.items())):
            raise _error("Invalid HTTP headers")
        connection["headers"] = headers
    else:
        raise _error("Choose stdio or streamable-http")
    interval = connection.get("poll_interval_seconds", 2)
    if type(interval) not in (int, float) or not 0.1 <= interval <= 10:
        raise _error("poll_interval_seconds must be between 0.1 and 10")
    connection["poll_interval_seconds"] = interval
    supplied_limits = _mapping(connection.get("limits", {}), "limits")
    if set(supplied_limits) - DEFAULT_LIMITS.keys():
        raise _error("Unknown query budget")
    limits = {**DEFAULT_LIMITS, **supplied_limits}
    for name, (minimum, maximum) in _LIMIT_RANGES.items():
        if type(limits[name]) is not int or not minimum <= limits[name] <= maximum:
            raise _error(f"Invalid {name}")
    connection["limits"] = limits
    sources = dict(_mapping(connection.get("sources"), "sources"))
    for name in ("state_file", "catalog_file", "publication_file"):
        if name in sources:
            sources[name] = _absolute(sources[name], name, path.parent)
    projects = _mapping(sources.get("projects"), "sources.projects")
    if not 1 <= len(projects) <= 256:
        raise _error("Configure 1 to 256 project aliases; each query selects at most 16")
    normalized = {}
    for name, entry in projects.items():
        if not isinstance(name, str) or not CONNECTION_ID.fullmatch(name):
            raise _error("Invalid project alias")
        entry = dict(_mapping(entry, "source project"))
        for field in ("manifest_file", "checkout_root"):
            if field in entry:
                entry[field] = _absolute(entry[field], field, path.parent)
        normalized[name] = entry
    sources["projects"] = normalized
    connection["sources"] = sources
    return connection, canonical_digest(connection)


def public_connection(connection_id: str, config: dict) -> dict:
    """Reviewable destination without executable arguments, auth values or notices."""
    destination = ({"url": config["url"]} if config["transport"] == "streamable-http"
                   else {"command": config["command"], "launch_digest": canonical_digest({
                       "command": config["command"], "args": config["args"], "env": config["env"],
                   })})
    return {
        "connection_id": connection_id, "adapter": config["adapter"],
        "transport": config["transport"], "destination": destination,
        "contract_version": config["contract_version"],
        "package_version": config["package_version"],
        "package_version_evidence": "operator_configuration", "live_qualified": False,
    }
