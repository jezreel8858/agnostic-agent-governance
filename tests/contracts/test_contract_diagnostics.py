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
