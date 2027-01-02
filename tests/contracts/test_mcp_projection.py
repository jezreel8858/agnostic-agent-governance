"""Contract parity without importing the optional transport."""

import json
from copy import deepcopy

import pytest
from jsonschema import Draft202012Validator

from aag.contracts.capabilities import GROUPS
from aag.contracts.validation import schema, validate
from aag.domain.errors import GovernanceError
from aag.interfaces import mcp_contracts as mcp

ALL = {name for group in GROUPS.values() for name in group} | {"ecosystem_plan_status"}
PUBLIC = {"list", "readiness", "status", "create", "join", "claim", "renew", "release", "handoff", "integration"}
WORK = {"type": "object", "required": ["request"], "properties": {"request": {"type": "object"}}}


def projected(name, original, enabled=ALL, bound=False):
    before = deepcopy(original)
    result = mcp.project_input(name, original, enabled, bound)
    assert original == before
    serialized = json.dumps(result)
    assert serialized == json.dumps(mcp.project_input(name, original, enabled, bound))
    assert "urn:aag" not in serialized and "$ref" not in serialized
    Draft202012Validator.check_schema(result)
    return result


def cases(contract):
    return {case["properties"]["action"]["const"]: case for case in contract["oneOf"]}


@pytest.mark.parametrize("bound", [False, True])
def test_work_projection_is_a_closed_canonical_subset(bound):
    source = schema("work_request")
    result = projected("work_context", WORK, bound=bound)
    assert result["required"] == ["request"]
    assert result["additionalProperties"] is False
    request = result["properties"]["request"]
    assert request["additionalProperties"] is False
    assert set(request["required"]) == set(source["required"]) - ({"window"} if bound else set())
    assert set(request["properties"]["action"]["enum"]) == PUBLIC == set(cases(request))
    assert set(request["properties"]) == {
        key for action in PUBLIC for key in cases(source)[action]["propertyNames"]["enum"]
    }
    for action, branch in cases(request).items():
        assert branch == cases(source)[action]
        assert list(mcp.work_fields(action, ALL)) == branch["propertyNames"]["enum"]
    for key, shape in request["properties"].items():
        if key not in {"action", "previous", "document_refs"}:
            assert shape == source["properties"][key]
    for admin in set(cases(source)) - PUBLIC:
        assert f'"{admin}"' not in json.dumps(request)
        assert not mcp.work_fields(admin, ALL)
        with pytest.raises(GovernanceError) as error:
            mcp.check_work_access({"action": admin}, ALL)
        assert error.value.code == "operator_required"
    request["properties"]["schema_version"].clear()
    assert source == schema("work_request")


def test_metadata_only_option_is_closed_for_reads_and_projected_from_v1():
    shape = projected("prepare", WORK)["properties"]["request"]
    read = {"schema_version": "1", "capability": "workspace.read", "effect": "read",
            "targets": ["answer.txt"], "request_id": "preimage"}
    validator = Draft202012Validator(shape)
    for params in ({}, {"metadata_only": True}, {"metadata_only": False}):
        request = dict(read, parameters=params)
        assert validate("operation_request", request) == request and validator.is_valid(request)
    for params in ({"metadata_only": 1}, {"metadata_only": None}, {"extra": True}):
        request = dict(read, parameters=params)
        with pytest.raises(GovernanceError):
            validate("operation_request", request)
        assert not validator.is_valid(request)


def test_projection_tracks_canonical_action_changes(monkeypatch):
    original = mcp.schema

    def extended(kind):
        contract = original(kind)
        if kind == "work_request":
            contract["properties"]["cursor"] = {"type": "integer", "minimum": 1}
            branch = cases(contract)["list"]
            branch["propertyNames"]["enum"].append("cursor")
            branch["required"].append("cursor")
        return contract

    monkeypatch.setattr(mcp, "schema", extended)
    envelope = projected("work_context", WORK, bound=True)
    validator = Draft202012Validator(envelope)
    request = {"schema_version": "1", "action": "list"}
    assert not validator.is_valid({"request": request})
    assert validator.is_valid({"request": {**request, "cursor": 1}})


def test_disabled_collaboration_keeps_claim_and_prunes_dependent_fields():
    enabled = ALL - set(GROUPS["collaboration"])
    request = projected("work_context", WORK, enabled)["properties"]["request"]
    assert set(cases(request)) == set(mcp.work_actions(enabled)) == PUBLIC - {"handoff"}
    assert not {"plan_id", "revision", "expected_version", "previous"} & request["properties"].keys()
    assert "dependentRequired" not in cases(request)["claim"]
    assert "task_id" in cases(request)["claim"]["propertyNames"]["enum"]
    assert list(mcp.work_fields("claim", enabled)) == cases(request)["claim"]["propertyNames"]["enum"]
    assert not mcp.work_fields("handoff", enabled)
    for restricted in ({"action": "handoff"}, {"action": "claim", "plan_id": "p"}):
        with pytest.raises(GovernanceError) as error:
            mcp.check_work_access(restricted, enabled)
        assert error.value.code == "collaboration_disabled"
    mcp.check_work_access({"action": "claim", "task_id": "task"}, enabled)


def test_disabled_documents_preserve_empty_returned_handoff():
    enabled = ALL - set(GROUPS["documents"])
    request = projected("work_context", WORK, enabled)["properties"]["request"]
    assert "document_refs" not in cases(request)["handoff"]["propertyNames"]["enum"]
    assert "document_refs" not in mcp.work_fields("handoff", enabled)
    assert "document_refs" not in request["properties"]
    reference = request["properties"]["previous"]["properties"]["handoff"]
    assert reference["required"] == schema("plan_handoff")["required"]
    # Local validates arrays before allowing any call, including nested handoffs.
    empty_refs = {"type": "array", "items": {"type": "object"}, "maxItems": 0}
    assert reference["properties"]["document_refs"] == empty_refs
    previous = {"handoff": {"document_refs": []}}
    mcp.check_work_access({"action": "handoff", "previous": previous}, enabled)
    previous["handoff"]["document_refs"].append({})
    for forbidden in ({"previous": previous}, {"document_refs": []}):
        with pytest.raises(GovernanceError) as error:
            mcp.check_work_access({"action": "handoff", **forbidden}, enabled)
        assert error.value.code == "documents_disabled"
    signature = {"type": "object", "properties": {"handoff": {}, "document_refs": {}}}
    plan = projected("plan_status", signature, enabled)
    assert set(plan["properties"]) == {"handoff", "document_refs"}
    assert plan["properties"]["handoff"]["anyOf"][0] == reference
    assert plan["properties"]["document_refs"]["anyOf"][0] == empty_refs
    validator = Draft202012Validator(plan)
    assert validator.is_valid({"document_refs": []})
    assert not validator.is_valid({"document_refs": [{}]})


@pytest.mark.parametrize("name", ["workspace_inventory", "workspace_roots"])
def test_bound_discovery_does_not_offer_a_window_selector(name):
    signature = {"type": "object", "properties": {"window": {"type": "string", "default": "hidden"}}}
    result = projected(name, signature, bound=True)
    assert "hidden" not in json.dumps(result)
    assert "window" not in result["properties"]
    validator = Draft202012Validator(result)
    assert validator.is_valid({})
    assert not validator.is_valid({"window": None})
    assert not validator.is_valid({"window": "other"})
    assert projected(name, signature)["properties"] == signature["properties"]


@pytest.mark.parametrize("bound", [False, True])
def test_context_shapes_require_every_v1_identifier_only_in_its_mode(bound):
    original = {"type": "object", "properties": {"project_ref": {}, "work_context": {}},
                "required": ["project_ref"]}
    result = projected("pending", original, bound=bound)
    assert ("work_context" in result["required"]) == bound
    assert result["properties"]["project_ref"] == schema("workspace_context")["properties"]["project_ref"]
    validator = Draft202012Validator(result)
    args = {"project_ref": "A@" + "a" * 64}
    assert validator.is_valid(args) is not bound
    assert validator.is_valid({**args, "work_context": None}) is not bound
    inventory = {"schema_version": "1", "window": "w", "inventory_generation": 1, **args}
    work = {**inventory, "work_id": "work-" + "0" * 32, "session_ref": "session-" + "1" * 32,
            "worktree_ref": "wt-" + "2" * 32, "generation": 0, "revision": 1}
    for kind, context in (("workspace_context", inventory), ("work_context", work)):
        assert set(context) == set(schema(kind)["required"]) == set(schema(kind)["properties"])
        assert validator.is_valid({**args, "work_context": validate(kind, context)})
        assert not validator.is_valid({**args, "work_context": {**context, "extra": 1}})
        for key in context:
            partial = {k: v for k, v in context.items() if k != key}
            assert not validator.is_valid({**args, "work_context": partial})


@pytest.mark.parametrize("tool", mcp.CONTRACTS)
def test_generic_arguments_use_v1_fields_and_discriminators(tool):
    parameters = mcp.CONTRACTS[tool]
    original = {"type": "object", "properties": dict.fromkeys(parameters, {})}
    fields = projected(tool, original)["properties"]
    for key, kind in parameters.items():
        shape = fields[key]
        if tool == "plan_status":
            shape = shape["anyOf"][0]
        if key == "document_refs":
            shape = shape["items"]
        source = schema(kind)
        assert shape["required"] == source["required"]
        assert shape["properties"]["schema_version"] == source["properties"]["schema_version"]
        if key == "handoff":
            continue
        assert set(shape["properties"]) == set(source["properties"])
        for field, rule in source["properties"].items():
            assert shape["properties"][field].keys() & {"type", "const", "enum"}
            for discriminator in ("enum", "const"):
                if discriminator in rule:
                    assert shape["properties"][field][discriminator] == rule[discriminator]
        if kind == "plan_record":
            assert [b["properties"]["kind"] for b in shape["oneOf"]] == [
                b["properties"]["kind"] for b in source["oneOf"]
            ]
