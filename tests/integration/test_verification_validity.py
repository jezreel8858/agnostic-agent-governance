"""One current verdict for a governed task, its records and all dependents."""

import json
import sqlite3
from contextlib import closing

import pytest
import test_tasks
from test_ecosystem_plans import A, B, artifact, link, target
from test_evolution_continuity import complete, guidance, handoff
from test_plans import fact, plan, review

from aag.application.ecosystem_plans import ecosystem_plan_status
from aag.application.service import GovernanceService, initialize_project
from aag.domain.errors import GovernanceError

project = test_tasks.project


def change_check_binding(project, report, replacement):
    run = report["runs"][1]["run"]
    inputs = run["result"]["verification"]["task_inputs"]
    if replacement is None:
        del inputs["workspace_binding"]
    else:
        inputs["workspace_binding"] = replacement
    with closing(sqlite3.connect(project.store.database)) as db, db:
        db.execute("UPDATE runs SET result_json=? WHERE run_id=?", (json.dumps(run["result"]), run["run_id"]))


@pytest.mark.parametrize("binding, reason", [
    (None, "verification_scope_unknown"), ("0" * 64, "verification_scope_changed"),
])
def test_historical_check_cannot_support_fresh_claims_or_unlock_dependents(project, tmp_path, binding, reason):
    report = complete(project, dependencies=True)
    receipt = project.record_plan(fact())
    saved = handoff(project, task_id="fix")
    workspace = tmp_path / "other"
    workspace.mkdir()
    initialize_project(workspace, "other")
    other = GovernanceService(workspace, runtime_dir=tmp_path / "runtime")
    local = project.plan_status("answer", export="json")
    shared = artifact([link(A, project, local), link(B, other, plan())],
                      dependencies=[{"task": target(B), "depends_on": target(A)}])

    def ecosystem():
        return ecosystem_plan_status("demo", shared, {A: project, B: other}.__getitem__)

    assert target(B) in ecosystem()["ready_tasks"]
    assert "dependent" in guidance(project)["available_task_ids"]
    change_check_binding(project, report, binding)
    current = project.execute_task("fix-answer", 1)
    assert current["status"] == "stale" and current["completion"] == report["completion"]
    assert not current["current_verification"]["valid"] and current["current_verification"]["reasons"] == [reason]
    assert current["runs"] == report["runs"]
    assert project.record_plan(fact()) == receipt
    assert project.record_plan(review(receipt))["position"] == 2
    for record, code in [(fact(2), "task_not_verified"), (review(receipt, 2), "stale_implementation")]:
        with pytest.raises(GovernanceError) as denied:
            project.record_plan(record)
        assert denied.value.code == code
    status = project.plan_status("answer")
    source = status["tasks"][0]
    assert status["version"] == 2 and status["next_task_id"] == "fix"
    assert not source["implementation_current"] and not source["review"]["current"]
    assert source["review"]["verdict"] == "PASS" and not source["observed_check_runs"]
    result = handoff(project, handoff=saved)
    assert result["status"] == "changed" and not result["reference"]["check_run_ids"]
    assert result["guidance"]["reuse"]["invalidations"] == [reason]
    assert guidance(project)["available_task_ids"] == ["independent"]
    blocked = ecosystem()
    assert blocked["partial"] and target(B) not in blocked["ready_tasks"]
    assert target(A, "dependent") not in blocked["ready_tasks"]
    assert blocked["projects"][1]["tasks"][0]["blocked_by"] == [target(A)]
    assert (project.workspace / "executions.txt").read_bytes() == b"x"


def test_interruption_cannot_finalize_an_unbound_check(project, monkeypatch):
    test_tasks.approved(project)

    def interrupt(*args):
        raise OSError("stop before completion")

    with monkeypatch.context() as patch:
        patch.setattr(project.store, "record_task_completion", interrupt)
        with pytest.raises(OSError, match="stop before completion"):
            project.execute_task("fix-answer", 1)
    change_check_binding(project, project.task_status("fix-answer", 1), None)
    recovered = project.execute_task("fix-answer", 1)
    assert recovered["completion"] is None
    assert "verification_scope_unknown" in recovered["current_verification"]["reasons"]
    assert (project.workspace / "executions.txt").read_bytes() == b"x"
