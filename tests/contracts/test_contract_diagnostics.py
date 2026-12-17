"""Contract hints use bundled names, including through references and variants."""

import pytest

from aag.contracts.validation import ContractError, schema, validate
from aag.domain.errors import GovernanceError


def _failure(contract, **payload):
    with pytest.raises(ContractError) as caught:
        validate(contract, {"schema_version": "1", **payload})
    error = caught.value
    assert isinstance(error, GovernanceError)
    assert error.contract == contract
    assert set(error.to_dict()) == {"code", "message"}
    assert "SENTINEL" not in repr((error, vars(error), error.to_dict()))
    assert error.__cause__ is error.__context__ is None
    return error


def _work(**payload):
    return _failure("work_request", window="test", **payload)


def test_contract_identity_and_version_do_not_echo_untrusted_identifiers():
    with pytest.raises(GovernanceError) as caught:
        validate("SENTINEL", {})
    assert caught.value.code == "unknown_contract"
    assert "SENTINEL" not in str(caught.value)
    error = _work(schema_version="SENTINEL")
    assert error.code == "unsupported_schema_version"
    assert (error.field, error.rule, error.expected) == ("schema_version", "const", ("1",))


def test_work_action_only_reports_requirements_for_the_selected_variant():
    error = _work(action="status")
    assert error.code == "invalid_contract"
    assert (error.field, error.rule, error.expected) == ("work_id", "required", ("work_id",))
    error = _work(action="join", role="SENTINEL")
    assert (error.field, error.rule) == ("role", "enum")
    assert error.expected == tuple(schema("work_request")["properties"]["role"]["enum"])
    error = _work(action=["SENTINEL"], work_id="SENTINEL")
    assert (error.field, error.rule, error.expected) == ("action", "enum", ())


@pytest.mark.parametrize(
    ("extra", "rule"),
    [
        ({"SENTINEL": "SENTINEL"}, "additionalProperties"),
        ({"role": "review"}, "propertyNames"),
        ({"work_id": "SENTINEL"}, "propertyNames"),
    ],
)
def test_work_extra_field_reports_only_names_allowed_for_list(extra, rule):
    error = _work(action="list", **extra)
    assert error.rule == rule
    assert set(error.expected) == {"action", "schema_version", "window", "reference", "limit", "after"}


def test_only_missing_dependencies_are_reported():
    error = _work(
        action="claim",
        work_id="work-" + "a" * 32,
        project_ref="test@" + "b" * 64,
        session_ref="session-" + "c" * 32,
        worktree_ref="wt-" + "d" * 32,
        generation=1,
        plan_id="SENTINEL",
        revision=1,
    )
    assert error.rule == "dependentRequired"
    assert error.expected == ("task_id", "expected_version")


def test_reference_array_and_arbitrary_map_keys_never_supply_diagnostic_names():
    error = _work(action="handoff", document_refs=[{
        "schema_version": "1", "kind": "SENTINEL", "id": "x", "revision": 1, "digest": "a" * 64,
    }])
    assert (error.field, error.rule, error.expected) == ("kind", "enum", ("memory", "specification"))
    error = _failure(
        "consultation_request", request_id="r", task_id="t", connection_id="c",
        project_ids=["p"], question="?", target_revisions={"SENTINEL": "C:/SENTINEL"},
    )
    assert (error.field, error.rule, error.expected) == ("target_revisions", "pattern", ())
    assert error.location == "target_revisions.*"
    error = _failure("citation_proposals", citations=[{"SENTINEL": "SENTINEL"}])
    assert (error.field, error.rule) == ("citations", "additionalProperties")
    assert "source_id" in error.expected


def test_other_discriminators_report_their_own_missing_fields():
    error = _failure(
        "plan_record", kind="review", plan_id="p", task_id="t", plan_revision=1,
        record_id="r", expected_version=0, summary="SENTINEL",
    )
    assert error.rule == "required"
    assert "implementation_id" in error.expected
    assert "pending" not in error.expected


@pytest.mark.parametrize(("group", "missing"), [("changes", "content"), ("checks", "inputs")])
def test_missing_task_field_belongs_to_the_array_element(group, missing):
    task = {
        "schema_version": "1", "task_id": "t", "proposal_revision": 1, "objective": "SENTINEL",
        "workflow": "bounded-change",
        "changes": [{"path": "SENTINEL", "before_sha256": None, "content": "SENTINEL"}],
        "checks": [{"name": "test", "inputs": ["SENTINEL"]}],
    }
    child = task[group][0]
    value = child.pop(missing)
    failure = _failure("task_request", **task)
    # Following the former root-level instruction makes a second contract error.
    misplaced = _failure("task_request", **task, **{missing: value})
    assert misplaced.rule == "additionalProperties" and missing not in misplaced.expected
    assert (failure.rule, failure.location, failure.expected) == ("required", group + "[]", (missing,))
    child[missing] = value
    assert validate("task_request", task) == task
    child["SENTINEL"] = {"SENTINEL": "C:/SENTINEL"}
    extra = _failure("task_request", **task)
    assert (extra.rule, extra.location) == ("additionalProperties", group + "[]")
    assert set(extra.expected) == child.keys() - {"SENTINEL"}
    if group == "changes":
        del child["SENTINEL"]
        child["before_sha256"] = "SENTINEL"
        union = _failure("task_request", **task)
        assert (union.rule, union.location) == ("oneOf", "changes[].before_sha256")


def test_locations_follow_only_schema_properties_and_array_items():
    previous = {"schema_version": "1", "authority": "guidance_only", "status": "current", "changes": [],
                "work_id": "work-" + "a"*32, "worktree_ref": "wt-" + "b"*32,
                "project_ref": "project@" + "c"*64, "branch": "SENTINEL", "head": "a"*40}
    error = _work(action="handoff", previous=previous)
    assert (error.location, error.expected) == ("previous", ("handoff",))
    previous.update(head="SENTINEL", handoff={})
    assert _work(action="handoff", previous=previous).location == "previous.head"
    error = _work(action="handoff", document_refs=[{"schema_version": "1", "kind": "SENTINEL"}])
    assert error.location == "document_refs[]"
    error = _work(action="import", remap={"SENTINEL": {"SENTINEL": "SENTINEL"}})
    assert error.rule == "additionalProperties" and "proposal_digest" in error.expected
    assert error.location.startswith("remap")
    error = _failure("plan_record", kind="progress", plan_id="p", task_id="t", plan_revision=1,
                     record_id="r", expected_version=0, summary="SENTINEL", **{"SENTINEL": "SENTINEL"})
    assert error.location == "" and error.rule == "unevaluatedProperties"
    assert "pending" in error.expected and "findings" not in error.expected
