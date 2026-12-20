"""Validate public v1 contracts against packaged schemas, without network access."""

from __future__ import annotations

import json
from collections.abc import Iterator
from importlib.resources import files
from threading import Lock
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError
from referencing import Registry, Resource
from referencing.exceptions import NoSuchResource, Unresolvable

from aag.domain.errors import GovernanceError
from aag.domain.serialization import json_copy

CONTRACT_KINDS = frozenset({
    "delegation_request", "delegation_context", "delegation_result",
    "module_manifest", "module_resource", "review_requirement", "review_provenance",
    "onboarding_windows", "onboarding_inspection", "onboarding_plan", "onboarding_result", "onboarding_verification",
    "verification_reuse",
    "plan_guidance", "plan_handoff", "handoff_check",
    "reviewed_document_ref", "memory", "specification",
    "engineering_risk",
    "workspace", "workspace_inventory", "work_handoff", "plan_transfer", "integration_report",
    "work_context", "workspace_context", "workspace_observation", "work_request",
    "test_snapshot", "test_integrity",
    "lab_corpus", "lab_report",
    "behavior_corpus", "behavior_result",
    "operation_request", "policy", "host_capabilities", "authorization", "decision",
    "pack_manifest", "workflow", "operation_result", "run", "task_request", "input_manifest", "task",
    "consultation_request", "consultation_report", "citation_proposals", "citation_report",
    "plan", "plan_record", "ecosystem_plan", "skill_manifest",
    "host_inventory", "host_registration", "host_comparison", "skill_audit",
    "plan_list", "plan_resume", "plan_resume_with_reuse", "project_resolution", "pending", "doctor",
})
_KINDS_BY_ID = {"urn:aag:contracts:v1:" + kind.replace("_", "-"): kind for kind in CONTRACT_KINDS}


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


def _references(value: Any, *, root: bool = False) -> Iterator[str]:
    if isinstance(value, dict):
        # Every bundled resource has exactly one identity and one dialect.
        if not root and ("$id" in value or "$schema" in value):
            raise ValueError("Unexpected embedded schema identity")
        for key, child in value.items():
            if key in {"$ref", "$dynamicRef"}:
                if not isinstance(child, str) or not (
                    child.startswith("#") or child.partition("#")[0] in _KINDS_BY_ID
                ):
                    raise ValueError("Unexpected contract reference")
                yield child
            else:
                yield from _references(child)
    elif isinstance(value, list):
        for child in value:
            yield from _references(child)


def _kind(kind: str) -> str:
    if type(kind) is not str:
        raise GovernanceError("unknown_contract", "Unknown contract kind.")
    normalized = kind.replace("-", "_")
    normalized = {"request": "operation_request", "host": "host_capabilities"}.get(normalized, normalized)
    if normalized not in CONTRACT_KINDS:
        raise GovernanceError("unknown_contract", "Unknown contract kind.")
    return normalized


def _no_external_retrieval(uri: str) -> Resource:
    raise NoSuchResource(ref=uri)


class _Bundle:
    """Publish only complete, checked dependency graphs. Never cache instance data."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._registry = Registry(retrieve=_no_external_retrieval)
        self._validators: dict[str, Draft202012Validator] = {}

    def validator(self, kind: str) -> Draft202012Validator:
        # lru_cache alone allows concurrent misses to repeat the entire load.
        try:
            with self._lock:
                if kind not in self._validators:
                    self._load(kind)
                return self._validators[kind]
        except (OSError, ValueError, TypeError, SchemaError, Unresolvable, RecursionError):
            # Don't retain schema contents or paths in the public error chain.
            pass
        raise GovernanceError(
            "invalid_bundled_schema", "The packaged contract schema is unavailable or invalid."
        )

    def _load(self, kind: str) -> None:
        directory = files("aag.contracts").joinpath("v1")
        pending = [kind]
        resources = {}
        references = {}
        while pending:
            name = pending.pop()
            if name in self._validators or name in references:
                continue
            definition = json.loads(directory.joinpath(name + ".schema.json").read_text(encoding="utf-8"))
            if not isinstance(definition, dict) or (
                _KINDS_BY_ID.get(definition.get("$id")) != name
                or definition.get("$schema") != "https://json-schema.org/draft/2020-12/schema"
            ):
                raise ValueError("Invalid schema identity or dialect")
            refs = tuple(dict.fromkeys(_references(definition, root=True)))
            Draft202012Validator.check_schema(definition)
            resources[definition["$id"]] = Resource.from_contents(definition)
            references[name] = refs
            pending.extend(_KINDS_BY_ID[r.partition("#")[0]] for r in refs if not r.startswith("#"))

        # Registry is immutable. Resolve even unused fragments before publishing,
        # including self-references and references across contracts.
        registry = self._registry.with_resources(resources.items())
        validators = {}
        for uri, resource in resources.items():
            name = _KINDS_BY_ID[uri]
            resolver = registry.resolver(uri)
            for ref in references[name]:
                if not isinstance(resolver.lookup(ref).contents, (dict, bool)):
                    raise ValueError("Reference does not identify a schema")
            validators[name] = Draft202012Validator(resource.contents, registry=registry)
        self._registry = registry
        self._validators.update(validators)


_bundle = _Bundle()


def schema(kind: str) -> dict[str, Any]:
    """Return a detached schema for inspection or documentation."""
    return json_copy(_bundle.validator(_kind(kind)).schema)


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
    validator = _bundle.validator(contract)
    errors = validator.iter_errors(value)
    error = next(errors, None)
    if error is not None:
        # A failed variant can make all of its own fields appear unevaluated.
        # Prefer the underlying failure from this same pass when available.
        if error.validator == "unevaluatedProperties" and not error.path:
            error = next(errors, error)
        raise _diagnostic(contract, validator.schema, value, error)
    return value
