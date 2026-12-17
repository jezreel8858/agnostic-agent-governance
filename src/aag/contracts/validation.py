"""Validate public v1 contracts against packaged schemas, without network access."""

from __future__ import annotations

import json
from functools import lru_cache
from importlib.resources import files
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from referencing import Registry, Resource
from referencing.exceptions import NoSuchResource

from aag.domain.errors import GovernanceError
from aag.domain.serialization import json_copy

CONTRACT_KINDS = frozenset({
    "onboarding_windows", "onboarding_inspection", "onboarding_plan", "onboarding_result", "onboarding_verification",
    "verification_reuse",
    "plan_guidance", "plan_handoff", "handoff_check",
    "reviewed_document_ref", "memory", "specification",
    "engineering_risk",
    "workspace", "workspace_inventory", "work_handoff", "plan_transfer", "integration_report",
    "work_context", "workspace_context", "workspace_observation", "work_request",
    "test_snapshot", "test_integrity",
    "behavior_corpus", "behavior_result",
    "operation_request", "policy", "host_capabilities", "authorization", "decision",
    "pack_manifest", "workflow", "operation_result", "run", "task_request", "input_manifest", "task",
    "consultation_request", "consultation_report", "citation_proposals", "citation_report",
    "plan", "plan_record", "ecosystem_plan", "skill_manifest",
    "host_inventory", "host_registration", "host_comparison", "skill_audit",
    "plan_list", "plan_resume", "plan_resume_with_reuse", "project_resolution", "pending", "doctor",
})
_SCHEMA_IDS = frozenset("urn:aag:contracts:v1:" + kind.replace("_", "-") for kind in CONTRACT_KINDS)


def _local_references_only(value: Any) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            if key in {"$ref", "$dynamicRef"} and (
                not isinstance(child, str)
                or not (child.startswith("#") or child.partition("#")[0] in _SCHEMA_IDS)
            ):
                raise GovernanceError("invalid_bundled_schema", "Contract schemas may only reference packaged definitions.")
            _local_references_only(child)
    elif isinstance(value, list):
        for child in value:
            _local_references_only(child)


def _kind(kind: str) -> str:
    if type(kind) is not str:
        raise GovernanceError("unknown_contract", "Unknown contract kind.")
    normalized = kind.replace("-", "_")
    normalized = {"request": "operation_request", "host": "host_capabilities"}.get(normalized, normalized)
    if normalized not in CONTRACT_KINDS:
        raise GovernanceError("unknown_contract", "Unknown contract kind: " + kind)
    return normalized


@lru_cache(maxsize=1)
def _bundled_schemas() -> dict[str, dict[str, Any]]:
    try:
        definitions = {}
        for kind in sorted(CONTRACT_KINDS):
            raw = files("aag.contracts").joinpath("v1", kind + ".schema.json").read_text(encoding="utf-8")
            definition = json.loads(raw)
            expected = "urn:aag:contracts:v1:" + kind.replace("_", "-")
            if not isinstance(definition, dict) or definition.get("$id") != expected:
                raise GovernanceError("invalid_bundled_schema", "The packaged schema identity is invalid.")
            _local_references_only(definition)
            Draft202012Validator.check_schema(definition)
            definitions[kind] = definition
        return definitions
    except (OSError, ValueError, SchemaError) as exc:
        if isinstance(exc, GovernanceError):
            raise
        raise GovernanceError("invalid_bundled_schema", "The packaged contract schema is unavailable or invalid.") from exc


def _no_external_retrieval(uri: str) -> Resource:
    raise NoSuchResource(ref=uri)


@lru_cache(maxsize=len(CONTRACT_KINDS))
def _validator(kind: str) -> Draft202012Validator:
    definitions = _bundled_schemas()
    registry = Registry(retrieve=_no_external_retrieval).with_resources(
        (definition["$id"], Resource.from_contents(definition))
        for definition in definitions.values()
    )
    return Draft202012Validator(definitions[kind], registry=registry)


def schema(kind: str) -> dict[str, Any]:
    """Return a detached schema for inspection or documentation."""
    return json_copy(_validator(_kind(kind)).schema)


def validate(kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Return a detached, validated payload or raise a stable contract error."""
    contract = _kind(kind)
    value = json_copy(payload)
    if value.get("schema_version") != "1":
        raise GovernanceError("unsupported_schema_version", "Public contracts require schema_version '1'.")
    error = next(_validator(contract).iter_errors(value), None)
    if error is not None:
        path = ".".join(str(part) for part in error.absolute_path) or "$"
        raise GovernanceError("invalid_contract", f"Invalid {contract} at {path}: {error.message}")
    return value
