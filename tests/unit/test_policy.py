"""Admission and lifecycle regressions independent of any host SDK."""

from dataclasses import replace

import pytest

from aag.domain.errors import GovernanceError
from aag.domain.lifecycle import can_transition, transition
from aag.domain.models import Authorization, HostCapabilities, OperationRequest, Policy
from aag.domain.policy import evaluate
from aag.domain.scope import validate_relative_target
from aag.domain.serialization import canonical_digest
from aag.packs import load_default_policy


@pytest.fixture
def host():
    return HostCapabilities(
        host="reference", surface="cli", version="test", platform="portable",
        capabilities=("workspace.read", "workspace.write", "process.execute"),
        controls=("target_scope", "preimage_digest", "result_observation", "command_allowlist"),
    )


def request(effect="read", **changes):
    capabilities = {"read": "workspace.read", "write": "workspace.write", "execute": "process.execute"}
    value = OperationRequest(
        request_id="request-1", capability=capabilities[effect], effect=effect,
        targets=("src/ação com espaços.py",), parameters={},
    )
    return replace(value, **changes) if changes else value


def authorize(operation):
    return Authorization("approval-1", canonical_digest(operation.to_dict()), "maintainer", "local_cli")


def test_read_is_admitted_without_a_mutation_approval(host):
    result = evaluate(request(), load_default_policy(), host)
    assert result.status == "allow"
    assert set(result.obligations) == {"target_scope", "result_observation"}


@pytest.mark.parametrize("effect", ["write", "execute"])
def test_effects_require_a_bound_authorization_even_with_permissive_policy(host, effect):
    policy = replace(load_default_policy(), approval_effects=())
    operation = request(effect)
    assert evaluate(operation, policy, host).status == "require_approval"
    assert evaluate(operation, policy, host, authorize(operation)).status == "allow"


@pytest.mark.parametrize("target", [".git/config", ".aag/policy.json", ".github/workflows/ci.yml", ".codex/config.toml", ".claude/settings.json", "AGENTS.md", "module/CLAUDE.md", "module/.GIT/config"])
def test_configuration_can_be_read_but_not_modified(host, target):
    policy = load_default_policy()
    assert evaluate(request(targets=(target,)), policy, host).status == "allow"
    preimage = request(targets=(target,), parameters={"metadata_only": True})
    assert evaluate(preimage, policy, host).reasons == ("protected_target",)
    operation = request("write", targets=(target,))
    result = evaluate(operation, policy, host, authorize(operation))
    assert result.status == "deny"
    assert result.reasons == ("protected_target",)


@pytest.mark.parametrize("target", ["", "/etc/passwd", "../outside.py", "src/../outside.py", "src/./file.py", "src//file.py", "src/", "C:/file.py", "C:file.py", "src/file.py:stream", "\\\\server\\share", "src\\file.py", "src/file.py.", "src/file.py ", "src/ leading.py", "src/CON", "src/con.txt", "src/LPT1.py", "src/COM¹.txt", "src/file?.py", "src/file*.py", "src/bad\x00.py", "src/bad\n.py"])
def test_ambiguous_or_escaping_paths_are_rejected_on_every_platform(target):
    with pytest.raises(GovernanceError, match=".") as error:
        validate_relative_target(target)
    assert error.value.code == "invalid_target_path"


def test_unicode_and_spaces_in_normal_relative_paths_are_supported():
    path = "módulo de teste/ação.py"
    assert validate_relative_target(path) == path


def test_empty_scope_is_not_a_workspace_wildcard(host):
    result = evaluate(request(targets=()), load_default_policy(), host)
    assert result.status == "deny"
    assert result.reasons == ("scope_required",)


def test_a_missing_capability_is_not_replaced_by_a_similar_one(host):
    result = evaluate(request(capability="workspace.delete"), load_default_policy(), host)
    assert result.status == "deny"
    assert result.reasons == ("capability_unavailable",)


def test_missing_required_control_prevents_read_admission(host):
    result = evaluate(request(), load_default_policy(), replace(host, controls=("result_observation",)))
    assert result.status == "deny"
    assert result.obligations == ("target_scope",)


def test_unavailable_structural_evidence_is_not_silently_dropped(host):
    result = evaluate(request(required_controls=("structural_evidence",)), load_default_policy(), host)
    assert result.status == "deny"
    assert result.obligations == ("structural_evidence",)


def test_missing_effect_control_policy_is_denied(host):
    policy = Policy(("read",), (), {}, ())
    assert evaluate(request(), policy, host).reasons == ("policy_controls_undefined",)


def test_external_mutations_other_than_knowledge_query_remain_unsupported(host):
    operation = replace(request(), effect="external_write", capability="external.publish")
    host = replace(host, capabilities=(*host.capabilities, "external.publish"))
    assert evaluate(operation, load_default_policy(), host).reasons == ("external_capability_unsupported",)


@pytest.mark.parametrize("changes", [
    {"request_id": "another-request"},
    {"targets": ("src/another.py",)},
    {"parameters": {"content": "changed after approval"}},
    {"required_controls": ("result_observation",)},
    {"capability": "workspace.read"},
])
def test_any_authorized_request_field_change_invalidates_authorization(host, changes):
    operation = request("write", parameters={"content": "approved", "nested": {"flag": True}})
    result = evaluate(replace(operation, **changes), load_default_policy(), host, authorize(operation))
    assert result.status == "deny"
    assert result.reasons == ("authorization_request_mismatch",)


def test_command_arguments_are_part_of_authorization(host):
    operation = request("execute", parameters={"check": "unit", "argv": ["python", "-m", "pytest", "tests/test_one.py"]})
    changed = replace(operation, parameters={"check": "unit", "argv": ["python", "-m", "pytest"]})
    assert evaluate(changed, load_default_policy(), host, authorize(operation)).reasons == ("authorization_request_mismatch",)


def test_parameters_are_detached_from_input_and_serialized_output():
    source = {"nested": {"value": [1, 2]}}
    operation = request(parameters=source)
    source["nested"]["value"].append(3)
    exported = operation.to_dict()
    exported["parameters"]["nested"]["value"].append(4)
    assert operation.parameters == {"nested": {"value": [1, 2]}}


def test_canonical_digest_has_stable_key_order_and_preserves_unicode_values():
    assert canonical_digest({"b": {"z": 2, "a": "ação"}, "a": 1}) == canonical_digest({"a": 1, "b": {"a": "ação", "z": 2}})
    assert canonical_digest({"a": "ação"}) != canonical_digest({"a": "acao"})


@pytest.mark.parametrize("payload", [{"x": float("nan")}, {"x": float("inf")}, {1: "coerced key"}, {"x": {1, 2}}, {"x": "\ud800"}])
def test_non_json_values_cannot_receive_authorization_digests(payload):
    with pytest.raises(GovernanceError) as error:
        canonical_digest(payload)
    assert error.value.code == "invalid_json"


def test_lifecycle_requires_reservation_before_completion():
    assert transition("pending_approval", "ready") == "ready"
    assert transition("ready", "running") == "running"
    assert transition("running", "succeeded") == "succeeded"
    assert not can_transition("pending_approval", "running")
    assert not can_transition("ready", "succeeded")


def test_uncertain_effects_cannot_be_automatically_reexecuted():
    assert transition("running", "needs_reconciliation") == "needs_reconciliation"
    assert not can_transition("needs_reconciliation", "ready", evidence="operator observed no effect")
    assert not can_transition("needs_reconciliation", "running", evidence="operator observed no effect")
    assert not can_transition("needs_reconciliation", "succeeded")
    assert transition("needs_reconciliation", "succeeded", evidence={"observation": "output digest inspected by operator"}) == "succeeded"
    assert transition("needs_reconciliation", "failed", evidence="operator confirmed operation did not complete") == "failed"


def test_terminal_states_do_not_implicitly_restart_a_request():
    assert not can_transition("succeeded", "running")
    assert not can_transition("failed", "ready")
    assert not can_transition("unknown", "ready")
