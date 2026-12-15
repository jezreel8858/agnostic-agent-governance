"""Remote consultation scope, exact authorization and local digest compatibility."""

from dataclasses import replace

import pytest

from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.knowledge import KNOWLEDGE_CONTROLS
from aag.domain.models import Authorization, HostCapabilities, OperationRequest
from aag.domain.policy import evaluate
from aag.domain.serialization import canonical_digest
from aag.packs import load_default_policy


def remote_scope():
    return {"connection_id": "operator", "destination_id": "remote:1",
            "collection_ref": "collection:project/1",
            "source_ids": ["source:repo/main", ".git"]}


def query(**updates):
    request = OperationRequest(
        "query-1", "knowledge.query", "external_write", (),
        {"question": "Which contract explains this behavior?", "task_id": "investigation-1"},
        remote=remote_scope(),
    )
    return replace(request, **updates) if updates else request


@pytest.fixture
def host():
    return HostCapabilities("reference", "knowledge", "test", "portable",
                            ("workspace.read", "workspace.write", "knowledge.query", "external.publish"),
                            (*KNOWLEDGE_CONTROLS, "target_scope", "preimage_digest"))


def authorize(request):
    return Authorization("approval-1", canonical_digest(request.to_dict()), "operator", "local_operator")


def test_explicit_remote_ids_are_data_and_not_workspace_paths(host):
    request = query()
    payload = request.to_dict()
    assert validate("operation_request", payload) == payload
    assert OperationRequest.from_dict(payload) == request
    # ':' and '/' have no filesystem meaning here; '.git' is an opaque source ID.
    decision = evaluate(request, load_default_policy(), host, authorize(request))
    assert decision.status == "allow"
    assert set(decision.obligations) == set(KNOWLEDGE_CONTROLS)


def test_local_request_serialization_and_digest_remain_exactly_compatible():
    payload = {"schema_version": "1", "request_id": "local-1", "capability": "workspace.read",
               "effect": "read", "targets": ["src/example.py"], "parameters": {}, "required_controls": []}
    request = OperationRequest.from_dict(payload)
    assert request.remote is None
    assert request.to_dict() == payload
    assert "remote" not in request.to_dict()
    assert canonical_digest(request.to_dict()) == canonical_digest(payload)
    assert validate("operation_request", payload) == payload


def test_remote_scope_is_detached_from_input_and_serialized_output():
    original = remote_scope()
    request = query(remote=original)
    original["source_ids"].append("not-in-request")
    exported = request.to_dict()
    exported["remote"]["source_ids"].append("also-not-in-request")
    assert request.remote == remote_scope()


def test_query_always_needs_authorization_even_if_policy_omits_approval_effects(host):
    policy = replace(load_default_policy(), approval_effects=())
    assert evaluate(query(), policy, host).status == "require_approval"
    assert evaluate(query(), policy, host, authorize(query())).status == "allow"


@pytest.mark.parametrize("changes,reason", [
    ({"effect": "read"}, "capability_effect_mismatch"),
    ({"targets": ("src/file.py",)}, "mixed_target_scope"),
    ({"remote": None}, "remote_scope_required"),
    ({"capability": "workspace.read", "effect": "read", "targets": ("src/file.py",)}, "unexpected_remote_scope"),
    ({"capability": "external.publish", "remote": None, "targets": ("src/file.py",)}, "external_capability_unsupported"),
])
def test_mixed_or_unavailable_operation_semantics_fail_closed(host, changes, reason):
    request = query(**changes)
    decision = evaluate(request, load_default_policy(), host, authorize(request))
    assert decision.status == "deny"
    assert decision.reasons == (reason,)
    with pytest.raises(GovernanceError):
        validate("operation_request", request.to_dict())


@pytest.mark.parametrize("control", KNOWLEDGE_CONTROLS)
def test_declared_capability_does_not_replace_a_missing_remote_control(host, control):
    incomplete = replace(host, controls=tuple(item for item in host.controls if item != control))
    decision = evaluate(query(), load_default_policy(), incomplete, authorize(query()))
    assert decision.status == "deny"
    assert decision.obligations == (control,)


def test_missing_provider_capability_cannot_be_enabled_by_the_request(host):
    unavailable = replace(host, capabilities=("workspace.read", "workspace.write"))
    assert evaluate(query(), load_default_policy(), unavailable).reasons == ("capability_unavailable",)


@pytest.mark.parametrize("change", ["question", "task_id", "connection_id", "destination_id", "collection_ref", "source_ids"])
def test_every_outbound_context_or_destination_change_invalidates_exact_approval(host, change):
    original = query()
    payload = original.to_dict()
    if change in {"question", "task_id"}:
        payload["parameters"][change] = "different"
    elif change == "source_ids":
        payload["remote"][change] = ["another-source"]
    else:
        payload["remote"][change] = "another-id"
    changed = OperationRequest.from_dict(payload)
    decision = evaluate(changed, load_default_policy(), host, authorize(original))
    assert decision.reasons == ("authorization_request_mismatch",)


@pytest.mark.parametrize("change", [
    {"source_ids": []}, {"source_ids": ["one", "one"]}, {"source_ids": "all"},
    {"source_ids": ["bad\nsource"]}, {"source_ids": ["trailing\n"]},
    {"connection_id": "with space"},
    {"destination_id": ""}, {"collection_ref": ""}, {"notebook_id": "old"}, {"provider": "model-selected"},
    {"source_ids": [str(number) for number in range(257)]},
])
def test_remote_scope_shape_and_identifiers_are_rejected_consistently(change):
    remote = {**remote_scope(), **change}
    with pytest.raises(GovernanceError):
        query(remote=remote)
    payload = query().to_dict()
    payload["remote"] = remote
    with pytest.raises(GovernanceError):
        validate("operation_request", payload)


def test_explicit_null_remote_is_not_an_alternative_local_payload():
    payload = {"schema_version": "1", "request_id": "local-1", "capability": "workspace.read",
               "effect": "read", "targets": ["file.py"], "parameters": {}, "remote": None}
    with pytest.raises(GovernanceError):
        OperationRequest.from_dict(payload)
    with pytest.raises(GovernanceError):
        validate("operation_request", payload)


def test_policy_rechecks_mutable_remote_data_in_a_frozen_request(host):
    request = query()
    request.remote["source_ids"] = []
    decision = evaluate(request, load_default_policy(), host)
    assert decision.status == "deny"
    assert decision.reasons == ("invalid_remote_scope",)
