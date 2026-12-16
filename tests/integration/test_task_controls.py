"""Policy controls must be available before the first governed effect."""

from dataclasses import replace

import pytest
import test_tasks
from test_evolution_continuity import governed, guidance, handoff

from aag.adapters.execution import local
from aag.application.service import inspect_task
from aag.domain.errors import GovernanceError

project = test_tasks.project


def lose_check_control(project):
    host = project.host
    project.host = replace(host, controls=tuple(c for c in host.controls if c != "command_allowlist"))
    return host


def assert_blocked(project):
    advice = guidance(project, "fix")
    assert advice["recommendation"]["reason_code"] == "control_unavailable"
    assert "fix" not in advice["available_task_ids"] and not advice["tasks"][0]["available"]
    assert advice["risk"]["profile"] == "high" and "controls_unavailable" in advice["risk"]["reasons"]
    assert "control_unavailable" in advice["reuse"]["invalidations"]
    assert "controls_unavailable" in inspect_task(project, "fix-answer", 1)["risk"]["reasons"]


@pytest.mark.parametrize("stage", ["prepared", "approved", "completed"])
def test_lost_check_control_blocks_advice_and_avoids_known_partial_write(project, stage):
    link = governed(project, dependencies=True)
    digest = link["proposal_digest"]
    if stage != "prepared":
        project.approve_task("fix-answer", 1, digest)
    if stage == "completed":
        project.execute_task("fix-answer", 1)
    original = project.task_status("fix-answer", 1)
    saved = handoff(project, task_id="fix")
    host = lose_check_control(project)
    assert_blocked(project)
    assert guidance(project)["selected_task_id"] == "independent"
    changed = handoff(project, handoff=saved)
    assert changed["status"] == "changed" and not changed["reference"]["check_run_ids"]
    assert changed["guidance"]["recommendation"]["reason_code"] == "control_unavailable"
    if stage == "prepared":
        with pytest.raises(GovernanceError) as denied:
            project.approve_task("fix-answer", 1, digest)
        assert denied.value.code == "operation_denied"
    else:
        assert project.execute_task("fix-answer", 1)["status"] == "stale"
    current = project.task_status("fix-answer", 1)
    assert current["status"] == "stale" and not current["current_verification"]["valid"]
    assert current["approval"] == original["approval"] and current["completion"] == original["completion"]
    assert current["runs"] == original["runs"]
    assert (project.workspace / "answer.txt").read_bytes() == (b"after" if stage == "completed" else b"before")
    assert (project.workspace / "executions.txt").exists() == (stage == "completed")
    project.host = host
    assert project.task_status("fix-answer", 1)["status"] == original["status"]
    if stage != "prepared":
        assert project.execute_task("fix-answer", 1)["status"] == "completed"
        assert (project.workspace / "executions.txt").read_bytes() == b"x"


def test_lost_control_during_recovery_does_not_replay_write_or_skip_check(project, monkeypatch):
    link = governed(project)
    project.approve_task("fix-answer", 1, link["proposal_digest"])
    execute = local.execute
    effects = []

    def interrupted(root, request, temporary):
        effects.append(request.effect)
        result = execute(root, request, temporary)
        if request.effect == "write":
            raise OSError("interrupted after writing")
        return result

    monkeypatch.setattr(local, "execute", interrupted)
    assert project.execute_task("fix-answer", 1)["status"] == "needs_reconciliation"
    host = lose_check_control(project)
    assert guidance(project)["recommendation"]["reason_code"] == "needs_reconciliation"
    reconciled = project.reconcile_task("fix-answer", 1)
    assert reconciled["status"] == "stale" and reconciled["completion"] is None
    assert_blocked(project)
    assert project.execute_task("fix-answer", 1)["status"] == "stale"
    assert effects == ["write"]
    project.host = host
    assert project.execute_task("fix-answer", 1)["status"] == "completed"
    assert effects == ["write", "execute"]
