"""Transport-neutral values. Construction validates data without I/O."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .errors import GovernanceError
from .knowledge import normalize_remote_scope
from .serialization import json_copy

SCHEMA_VERSION = "1"
EFFECTS = frozenset({"read", "write", "execute", "external_write"})
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")


def _text(value: Any, name: str) -> None:
    if type(value) is not str or not value.strip() or "\x00" in value:
        raise GovernanceError("invalid_contract", f"{name} must be a non-empty string.")


def _version(value: Any) -> None:
    if type(value) is not str or value != SCHEMA_VERSION:
        raise GovernanceError("unsupported_schema_version", "Only schema_version '1' is supported.")


def _strings(value: Any, name: str) -> tuple[str, ...]:
    if type(value) not in (list, tuple):
        raise GovernanceError("invalid_contract", f"{name} must be an array of unique strings.")
    for item in value:
        _text(item, name)
    if len(set(value)) != len(value):
        raise GovernanceError("invalid_contract", f"{name} must not contain duplicates.")
    return tuple(value)


def _payload(value: Any, required: set[str], optional: set[str] | None = None) -> dict[str, Any]:
    if type(value) is not dict:
        raise GovernanceError("invalid_contract", "A contract must be a JSON object.")
    allowed = required | (optional or set())
    if missing := required - value.keys():
        raise GovernanceError("invalid_contract", "Missing required fields: " + ", ".join(sorted(missing)))
    if extra := value.keys() - allowed:
        raise GovernanceError("invalid_contract", "Unknown fields: " + ", ".join(sorted(map(str, extra))))
    _version(value.get("schema_version"))
    return value


@dataclass(frozen=True)
class OperationRequest:
    request_id: str
    capability: str
    effect: str
    targets: tuple[str, ...]
    parameters: dict[str, Any]
    required_controls: tuple[str, ...] = ()
    schema_version: str = SCHEMA_VERSION
    remote: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        _version(self.schema_version)
        _text(self.request_id, "request_id")
        _text(self.capability, "capability")
        _text(self.effect, "effect")
        if self.effect not in EFFECTS:
            raise GovernanceError("unsupported_effect", "The requested effect is not supported.")
        object.__setattr__(self, "targets", _strings(self.targets, "targets"))
        object.__setattr__(self, "required_controls", _strings(self.required_controls, "required_controls"))
        object.__setattr__(self, "parameters", json_copy(self.parameters))
        if self.remote is not None:
            object.__setattr__(self, "remote", normalize_remote_scope(self.remote))

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> OperationRequest:
        value = _payload(payload, {"schema_version", "request_id", "capability", "effect", "targets", "parameters"}, {"required_controls", "remote"})
        if "remote" in value and value["remote"] is None:
            raise GovernanceError("invalid_remote_scope", "Omit remote for local operations")
        return cls(**value)

    def to_dict(self) -> dict[str, Any]:
        result = {"schema_version": self.schema_version, "request_id": self.request_id,
                  "capability": self.capability, "effect": self.effect, "targets": list(self.targets),
                  "parameters": json_copy(self.parameters), "required_controls": list(self.required_controls)}
        if self.remote is not None:
            result["remote"] = json_copy(self.remote)
        return result


@dataclass(frozen=True)
class Policy:
    allowed_effects: tuple[str, ...]
    protected_paths: tuple[str, ...]
    required_controls: dict[str, tuple[str, ...]]
    approval_effects: tuple[str, ...]
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self) -> None:
        _version(self.schema_version)
        for name in ("allowed_effects", "protected_paths", "approval_effects"):
            object.__setattr__(self, name, _strings(getattr(self, name), name))
        if (set(self.allowed_effects) | set(self.approval_effects)) - EFFECTS:
            raise GovernanceError("unsupported_effect", "The policy contains an unsupported effect.")
        if type(self.required_controls) is not dict or set(self.required_controls) - EFFECTS:
            raise GovernanceError("invalid_contract", "Policy control requirements must be keyed by supported effect.")
        controls = {effect: _strings(values, "required_controls." + effect)
                    for effect, values in self.required_controls.items()}
        object.__setattr__(self, "required_controls", controls)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> Policy:
        return cls(**_payload(payload, {"schema_version", "allowed_effects", "protected_paths", "required_controls", "approval_effects"}))

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": self.schema_version, "allowed_effects": list(self.allowed_effects),
                "protected_paths": list(self.protected_paths),
                "required_controls": {key: list(values) for key, values in self.required_controls.items()},
                "approval_effects": list(self.approval_effects)}


@dataclass(frozen=True)
class HostCapabilities:
    host: str
    surface: str
    version: str
    platform: str
    capabilities: tuple[str, ...]
    controls: tuple[str, ...]
    evidence_level: str = "reference"
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self) -> None:
        _version(self.schema_version)
        for name in ("host", "surface", "version", "platform", "evidence_level"):
            _text(getattr(self, name), name)
        object.__setattr__(self, "capabilities", _strings(self.capabilities, "capabilities"))
        object.__setattr__(self, "controls", _strings(self.controls, "controls"))

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> HostCapabilities:
        return cls(**_payload(payload, {"schema_version", "host", "surface", "version", "platform", "capabilities", "controls"}, {"evidence_level"}))

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": self.schema_version, "host": self.host, "surface": self.surface,
                "version": self.version, "platform": self.platform, "capabilities": list(self.capabilities),
                "controls": list(self.controls), "evidence_level": self.evidence_level}


@dataclass(frozen=True)
class Authorization:
    authorization_id: str
    request_digest: str
    actor: str
    source: str
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self) -> None:
        _version(self.schema_version)
        for name in ("authorization_id", "actor", "source"):
            _text(getattr(self, name), name)
        if type(self.request_digest) is not str or not _DIGEST.fullmatch(self.request_digest):
            raise GovernanceError("invalid_contract", "request_digest must be a lowercase SHA-256 digest.")

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> Authorization:
        return cls(**_payload(payload, {"schema_version", "authorization_id", "request_digest", "actor", "source"}))

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": self.schema_version, "authorization_id": self.authorization_id,
                "request_digest": self.request_digest, "actor": self.actor, "source": self.source}


@dataclass(frozen=True)
class Decision:
    status: str
    reasons: tuple[str, ...]
    obligations: tuple[str, ...] = field(default_factory=tuple)
    schema_version: str = SCHEMA_VERSION

    def __post_init__(self) -> None:
        _version(self.schema_version)
        _text(self.status, "status")
        if self.status not in {"allow", "require_approval", "deny"}:
            raise GovernanceError("invalid_contract", "Unknown governance decision status.")
        object.__setattr__(self, "reasons", _strings(self.reasons, "reasons"))
        object.__setattr__(self, "obligations", _strings(self.obligations, "obligations"))

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> Decision:
        return cls(**_payload(payload, {"schema_version", "status", "reasons", "obligations"}))

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": self.schema_version, "status": self.status,
                "reasons": list(self.reasons), "obligations": list(self.obligations)}
