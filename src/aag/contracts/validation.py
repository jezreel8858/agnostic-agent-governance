"""Validate public v1 contracts against packaged schemas, without network access."""

from __future__ import annotations

import json
from functools import lru_cache
from importlib.resources import files
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError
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


class ContractError(GovernanceError):
    """One failed schema rule. Never retain the instance or the validator's raw error."""

    def __init__(
        self,
        contract: str,
        rule: str,
        field: str | None = None,
        expected: tuple[str, ...] = (),
        *,
        code: str = "invalid_contract",
        location: str | None = None,
    ) -> None:
        self.contract = contract
        self.rule = rule
        self.field = field
        self.expected = expected
        # For missing fields this identifies the receiving object, not the first
        # missing property. Keep field and the public CLI message compatible.
        self.location = location if location is not None else (
            "" if rule in {"required", "dependentRequired"} else field or ""
        )
        message = f"Invalid {contract} at {field or '$'}: {rule}."
        if code == "unsupported_schema_version":
            message = "Public contracts require schema_version '1'."
        super().__init__(code, message)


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
        raise GovernanceError("unknown_contract", "Unknown contract kind.")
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


def _schema_location(error: ValidationError) -> tuple[str, str | None]:
    """Follow trusted schema edges, including across resolved references and variants."""
    path = iter(error.absolute_schema_path)
    parts = []
    field = None
    for keyword in path:
        if keyword == "properties":
            field = next(path)
            parts.append(field)
        elif keyword == "items" and parts:
            parts[-1] += "[]"
        elif keyword == "patternProperties":
            next(path)  # Never print a regex or the instance key it matched.
            parts.append("*")
        elif keyword == "additionalProperties" and error.validator != "additionalProperties":
            parts.append("*")
    return ".".join(parts), field


def _diagnostic(
    contract: str, definition: dict, value: dict, error: ValidationError
) -> ContractError:
    """Select a single trusted hint from the existing validation tree."""
    # Branch errors for the other variants have unrelated requirements. Only
    # inspect the branch selected by a bundled discriminator, never its siblings.
    discriminator = {"work_request": "action", "plan_record": "kind"}.get(contract)
    if discriminator:
        variants = definition["oneOf"]
        choices = tuple(v["properties"][discriminator]["const"] for v in variants)
        if discriminator not in value:
            return ContractError(contract, "required", discriminator, (discriminator,))
        selected = value[discriminator]
        if selected not in choices:
            # The interface selects the subset of actions it can publish.
            expected = () if discriminator == "action" else choices
            return ContractError(contract, "enum", discriminator, expected)
        index = choices.index(selected)
        branch = variants[index]
        if not error.path and error.validator == "oneOf":
            error = next((e for e in error.context if e.schema_path[0] == index), error)
        elif not error.path and error.validator == "unevaluatedProperties":
            fields = definition["properties"] | branch["properties"]
            return ContractError(contract, "unevaluatedProperties", expected=tuple(fields))
        elif "propertyNames" in branch:
            # A value may fail a common rule before the validator reaches
            # oneOf. Do not suggest fixing a field excluded from this variant.
            allowed = tuple(branch["propertyNames"]["enum"])
            if not error.path and error.validator == "additionalProperties":
                return ContractError(contract, "additionalProperties", expected=allowed)
            if error.path and error.path[0] not in allowed:
                return ContractError(contract, "propertyNames", expected=allowed)

    location, field = _schema_location(error)
    rule = error.validator or "schema"
    constraint = error.validator_value
    expected = ()
    if rule == "required":
        expected = tuple(name for name in constraint if name not in error.instance)
        field = expected[0]
    elif rule == "dependentRequired":
        expected = tuple(dict.fromkeys(
            name for key, names in constraint.items() if key in error.instance
            for name in names if name not in error.instance
        ))
        field = expected[0]
    elif rule == "additionalProperties":
        expected = tuple(error.schema.get("properties", {}))
    elif "propertyNames" in error.absolute_schema_path:
        if rule == "enum":
            expected = tuple(constraint)
        rule = "propertyNames"
    elif rule in {"enum", "type", "const"}:
        expected = tuple(map(str, constraint)) if isinstance(constraint, list) else (str(constraint),)
    return ContractError(contract, rule, field, expected, location=location)


def validate(kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Return a detached, validated payload or raise a stable contract error."""
    contract = _kind(kind)
    value = json_copy(payload)
    if value.get("schema_version") != "1":
        raise ContractError(contract, "const", "schema_version", ("1",), code="unsupported_schema_version")
    validator = _validator(contract)
    errors = validator.iter_errors(value)
    error = next(errors, None)
    if error is not None:
        # A failed variant can make all of its own fields appear unevaluated.
        # Prefer the underlying failure from this same pass when available.
        if error.validator == "unevaluatedProperties" and not error.path:
            error = next(errors, error)
        raise _diagnostic(contract, validator.schema, value, error)
    return value
