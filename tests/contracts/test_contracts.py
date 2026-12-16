"""Public contract validation, trust boundaries and bundled-pack consistency."""

import re

import pytest

from aag.adapters.execution import local
from aag.adapters.storage.sqlite import RunStore
from aag.contracts.validation import CONTRACT_KINDS, schema, validate
from aag.domain.errors import GovernanceError
from aag.domain.models import Authorization, Decision, HostCapabilities, OperationRequest
from aag.domain.serialization import canonical_digest
from aag.packs import load_manifest, load_policy, load_workflow, read_pack_file


def operation_payload():
    return {
        "schema_version": "1", "request_id": "request-1", "capability": "workspace.write",
        "effect": "write", "targets": ["src/example.py"],
        "parameters": {"changes": [{"path": "src/example.py", "before_sha256": None, "content": "value = 1\n"}]},
        "required_controls": [],
    }


@pytest.mark.parametrize("kind,model", [
    ("operation_request", lambda: OperationRequest.from_dict(operation_payload())),
    ("policy", load_policy),
    ("host_capabilities", lambda: HostCapabilities("reference", "cli", "1", "linux", ("workspace.read",), ("target_scope",))),
    ("authorization", lambda: Authorization("approval-1", "a" * 64, "maintainer", "local_cli")),
    ("decision", lambda: Decision("deny", ("control_unavailable",), ("target_scope",))),
])
def test_model_payloads_satisfy_public_contract_and_round_trip(kind, model):
    instance = model()
    payload = instance.to_dict()
    assert validate(kind, payload) == payload
    assert type(instance).from_dict(payload) == instance


@pytest.mark.parametrize("version", [None, 1, "", "2", True])
def test_contract_version_is_explicit_and_not_coerced(version):
    payload = operation_payload()
    if version is None:
        del payload["schema_version"]
    else:
        payload["schema_version"] = version
    with pytest.raises(GovernanceError):
        validate("operation_request", payload)
    with pytest.raises(GovernanceError):
        OperationRequest.from_dict(payload)


@pytest.mark.parametrize("field", ["request_id", "capability", "effect", "targets", "parameters"])
def test_missing_operation_fields_are_not_inferred(field):
    payload = operation_payload()
    del payload[field]
    with pytest.raises(GovernanceError):
        validate("operation_request", payload)
    with pytest.raises(GovernanceError):
        OperationRequest.from_dict(payload)


@pytest.mark.parametrize("field,value", [
    ("approval", True), ("authorization", {"actor": "user", "source": "trusted"}),
    ("host_capabilities", {"controls": ["sandbox"]}), ("allow_all", True),
])
def test_model_cannot_add_authority_fields_to_an_operation(field, value):
    payload = operation_payload()
    payload[field] = value
    with pytest.raises(GovernanceError):
        validate("operation_request", payload)
    with pytest.raises(GovernanceError):
        OperationRequest.from_dict(payload)


@pytest.mark.parametrize("changes", [
    {"parameters": []}, {"parameters": {"bad": float("nan")}},
    {"targets": "src/example.py"}, {"targets": ["a.py", "a.py"]},
    {"required_controls": [False]}, {"effect": "administrator"}, {"capability": "  "},
])
def test_malformed_operation_payloads_fail_closed(changes):
    with pytest.raises(GovernanceError):
        validate("operation_request", {**operation_payload(), **changes})


def test_validation_returns_detached_input_and_keeps_all_parameters():
    payload = operation_payload()
    result = validate("operation_request", payload)
    assert result["parameters"] == payload["parameters"]
    result["parameters"]["changes"][0]["content"] = "different"
    assert payload["parameters"]["changes"][0]["content"] == "value = 1\n"


def test_every_schema_is_bundled_and_uses_only_local_references():
    def refs(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key in {"$ref", "$dynamicRef"}:
                    yield child
                yield from refs(child)
        elif isinstance(value, list):
            for child in value:
                yield from refs(child)
    bundled_ids = {schema(kind)["$id"] for kind in CONTRACT_KINDS}
    for kind in CONTRACT_KINDS:
        definition = schema(kind)
        assert definition["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        assert all(ref.startswith("#") or ref.partition("#")[0] in bundled_ids
                   for ref in refs(definition))
    with pytest.raises(GovernanceError):
        schema("../../outside")


@pytest.fixture
def stored_run(tmp_path):
    store = RunStore(tmp_path / "runs.sqlite3", workspace=tmp_path)
    request = OperationRequest.from_dict(operation_payload()).to_dict()
    policy = load_policy().to_dict()
    row = store.prepare(
        request=request, request_digest=canonical_digest(request), policy=policy,
        policy_digest=canonical_digest(policy), project_digest=canonical_digest({"project": "test"}),
        host=local.capabilities().to_dict(), status="pending_approval",
    )
    return store, row


def test_run_envelope_accepts_actual_store_lifecycle_and_status(stored_run):
    store, row = stored_run
    assert validate("run", row) == row
    prepared = {**row, "decision": Decision("require_approval", ("authorization_required",)).to_dict()}
    assert validate("run", prepared) == prepared
    authorization = Authorization("approval-1", row["request_digest"], "test", "local_operator")
    row = store.advance(row["run_id"], row["revision"], "ready",
                        authorization=authorization.to_dict())
    row = store.advance(row["run_id"], row["revision"], "running")
    result = {"schema_version": "1", "outcome": "succeeded", "evidence": [{"path": "src/example.py"}],
              "verification": {"kind": "content_sha256", "semantic_review": False}}
    row = store.advance(row["run_id"], row["revision"], "succeeded", result=result)
    status = {**row, "events": store.events(row["run_id"])}
    assert validate("run", status) == status
    assert [event["revision"] for event in status["events"]] == [0, 1, 2, 3]
    assert all(set(event) == {"revision", "kind", "payload", "created_at"}
               for event in status["events"])


def test_run_envelope_accepts_uncertain_and_reconciliation_response(stored_run):
    store, row = stored_run
    row = store.advance(row["run_id"], row["revision"], "ready")
    row = store.advance(row["run_id"], row["revision"], "running")
    result = {"schema_version": "1", "outcome": "unknown",
              "error": {"code": "execution_error", "message": "interrupted"}}
    row = store.advance(row["run_id"], row["revision"], "needs_reconciliation", result=result)
    response = {**row, "reconciliation": {"schema_version": "1", "outcome": "unknown",
                                          "reason": "operator_reconciliation_required"}}
    assert validate("run", response) == response


@pytest.mark.parametrize("field,value", [
    ("schema_version", "2"), ("revision", -1), ("status", "retry"),
    ("request_digest", "not-a-digest"), ("additional_authority", True),
    ("authorization", {"schema_version": "1", "actor": "model"}),
    ("result", {"schema_version": "1", "outcome": "allowed"}),
    ("events", [{"revision": 0, "kind": "prepared", "payload": {}, "created_at": "now",
                 "payload_json": "{}"}]),
])
def test_run_envelope_rejects_malformed_response_fields(stored_run, field, value):
    _, row = stored_run
    with pytest.raises(GovernanceError):
        validate("run", {**row, field: value})


def test_run_envelope_rejects_missing_fields_and_wrong_nested_version(stored_run):
    _, row = stored_run
    missing = {key: value for key, value in row.items() if key != "policy_digest"}
    with pytest.raises(GovernanceError):
        validate("run", missing)
    row["request"]["schema_version"] = "2"
    with pytest.raises(GovernanceError):
        validate("run", row)


def test_operation_result_accepts_actual_reference_read(tmp_path):
    (tmp_path / "example.txt").write_text("observed\n", encoding="utf-8")
    request = OperationRequest("read-1", "workspace.read", "read", ("example.txt",), {})
    result = local.execute(tmp_path, request, tmp_path)
    assert validate("operation_result", result) == result
    assert result["verification"]["semantic_review"] is False


@pytest.mark.parametrize("changes", [
    {"schema_version": "2"}, {"outcome": "allowed"}, {"evidence": ["proof"]},
    {"verification": True}, {"error": {"code": "failure"}}, {"grants_authority": True},
])
def test_operation_result_rejects_malformed_payloads(changes):
    result = {"schema_version": "1", "outcome": "failed", **changes}
    with pytest.raises(GovernanceError):
        validate("operation_result", result)


def test_operation_result_requires_explicit_version():
    with pytest.raises(GovernanceError):
        validate("operation_result", {"outcome": "succeeded"})


def test_pack_workflows_and_skills_resolve_from_manifest():
    manifest = load_manifest()
    assert {item["id"] for item in manifest["workflows"]} == {"review", "bounded-change"}
    assert read_pack_file(manifest["instructions"]).strip()
    for item in manifest["skills"]:
        content = read_pack_file(item["path"])
        assert re.search(r"^name: " + re.escape(item["id"]) + r"$", content, re.MULTILINE)
        assert re.search(r"^description: .+", content, re.MULTILINE)
    for item in manifest["workflows"]:
        assert load_workflow(item["id"])["id"] == item["id"]
    assert [step["effect"] for step in load_workflow("review")["steps"]] == ["read"]
    assert [step["effect"] for step in load_workflow("bounded-change")["steps"]] == ["read", "write", "execute"]


def test_pack_loader_never_discovers_external_paths_or_plugins():
    with pytest.raises(GovernanceError):
        read_pack_file("../policy.json")
    with pytest.raises(GovernanceError):
        load_manifest("another-provider")
    with pytest.raises(GovernanceError):
        load_workflow("undeclared")


def test_no_provider_sdk_is_imported_by_domain_modules():
    # A subprocess starts with no test adapters imported; dependency separation is
    # checked by importability, not by pretending a mock is a live host.
    import subprocess
    import sys
    program = "import sys; import aag.domain.policy, aag.domain.lifecycle; forbidden=('openai','anthropic','copilot','mcp'); assert not any(name.split('.')[0] in forbidden for name in sys.modules)"
    subprocess.run([sys.executable, "-c", program], check=True)
