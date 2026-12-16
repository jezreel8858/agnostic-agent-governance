"""Shared run behavior with synthetic storage and executor, without a host or project."""

from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, call, create_autospec

import pytest

from aag.application.operations import Executor, OperationContext, Operations
from aag.domain.errors import GovernanceError
from aag.domain.models import HostCapabilities, OperationRequest, Policy
from aag.domain.serialization import canonical_digest


@pytest.fixture
def operations():
    policy = Policy(("read",), (), {"read": ("target_scope",)}, ())
    context = OperationContext("project.yaml", "a" * 64, policy, Mock())
    host = HostCapabilities("fixture", "test", "1", "test", ("workspace.read",), ("target_scope",))
    return Operations(
        workspace=Path("workspace"), temporary=Path("tmp"), store=Mock(), lock=nullcontext(),
        executor=create_autospec(Executor, instance=True, EXECUTION_SOURCE="fixture"),
        host=host, context=Mock(return_value=context),
        observe=Mock(),
    )


@pytest.mark.parametrize("method", ["evaluate_request", "prepare"])
def test_invalid_contract_is_rejected_before_loading_project(operations, method):
    with pytest.raises(GovernanceError) as caught:
        getattr(operations, method)({"schema_version": "1"})
    assert caught.value.code == "invalid_contract"
    operations.context.assert_not_called()


def test_diagnostic_and_persisted_request_share_one_admission_path(operations):
    request = OperationRequest("read", "workspace.read", "read", ("file",), {}).to_dict()
    diagnostic = operations.evaluate_request(request)
    assert diagnostic["diagnostic_only"] is True
    assert "policy" not in diagnostic and "status" not in diagnostic
    operations.store.prepare.assert_not_called()
    operations.store.prepare.side_effect = lambda **row: row
    prepared = operations.prepare(request)
    assert diagnostic == {k: v for k, v in prepared.items() if k not in {"status", "policy"}} | {
        "diagnostic_only": True,
    }
    assert canonical_digest(prepared["policy"]) == diagnostic["policy_digest"]
    assert prepared["status"] == "ready"
    operations.context.return_value = replace(
        operations.context.return_value, policy=Policy((), (), {}, ()),
    )
    with pytest.raises(GovernanceError) as caught:
        operations.check_approval(prepared)
    assert caught.value.code == "policy_changed"


def test_execute_uses_injected_executor_and_records_its_evidence(operations):
    request = OperationRequest("read", "workspace.read", "read", ("file",), {})
    snapshot, _ = operations.plan(request.to_dict())
    operations.store.task_for_run.return_value = None
    operations.store.get.return_value = {
        **snapshot, "run_id": "run", "revision": 0, "authorization": None,
    }
    operations.store.advance.side_effect = lambda run_id, revision, status, **fields: {
        "run_id": run_id, "revision": revision + 1, "status": status, **fields,
    }
    result = {"schema_version": "1", "outcome": "succeeded", "verification": {"kind": "synthetic"}}
    operations.executor.execute.return_value = result

    completed = operations.execute("run")

    operations.executor.execute.assert_called_once_with(
        operations.workspace, request, operations.temporary,
    )
    assert operations.store.advance.call_args_list == [
        call("run", 0, "running"),
        call("run", 1, "succeeded", result=result,
             evidence={"source": "fixture", "verification": result["verification"]}),
    ]
    assert completed["status"] == "succeeded"
    assert completed["result"] == result


def test_wrong_task_revision_cannot_claim_or_execute_a_child(operations):
    operations.store.task_for_run.return_value = {"task_id": "proposal", "proposal_revision": 2}
    with pytest.raises(GovernanceError) as caught:
        operations.execute("child", owner=("proposal", 1))
    assert caught.value.code == "task_operation_managed"
    operations.store.advance.assert_not_called()
    operations.executor.execute.assert_not_called()


@pytest.mark.parametrize("action", ["approve", "execute"])
def test_changed_stored_policy_cannot_remove_controls(operations, action):
    request = OperationRequest("read", "workspace.read", "read", ("file",), {}).to_dict()
    snapshot, _ = operations.plan(request)
    snapshot["policy"]["required_controls"]["read"] = []
    operations.store.task_for_run.return_value = None
    operations.store.get.return_value = {
        **snapshot, "run_id": "run", "revision": 0, "authorization": None,
        "status": "pending_approval" if action == "approve" else "ready",
    }
    with pytest.raises(GovernanceError) as caught:
        if action == "approve":
            operations.approve("run", snapshot["request_digest"])
        else:
            operations.execute("run")
    assert caught.value.code == "stored_policy_mismatch"
    operations.store.advance.assert_not_called()
    operations.executor.execute.assert_not_called()
