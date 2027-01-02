"""Task-level authorization, evidence freshness and recovery through real effects."""

from __future__ import annotations

import copy
import json
import os
import shutil
import sys
from dataclasses import replace

import pytest
import yaml

from aag.adapters.evidence.filesystem import sha256
from aag.adapters.execution import local
from aag.application.project import initialize
from aag.application.service import GovernanceService
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.tasks import completion_reasons, current_verification


@pytest.fixture
def project(tmp_path):
    workspace = tmp_path / "projeto com acentos ç"
    workspace.mkdir()
    initialize(workspace)
    (workspace / "answer.txt").write_text("before", encoding="utf-8")
    (workspace / "dependency.txt").write_text("declared dependency", encoding="utf-8")
    (workspace / "check.py").write_text(
        "from pathlib import Path\n"
        "assert Path('answer.txt').read_text(encoding='utf-8') == 'after'\n"
        "counter = Path('executions.txt')\n"
        "counter.write_text(counter.read_text() + 'x' if counter.exists() else 'x')\n",
        encoding="utf-8",
    )
    config_path = workspace / ".aag" / "project.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    config["checks"] = {"focused": {"argv": ["{python}", "-B", "check.py"], "timeout_seconds": 10}}
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    return GovernanceService(workspace, runtime_dir=tmp_path / "runtime")


def task_payload(**updates):
    return {
        "schema_version": "1", "task_id": "fix-answer", "proposal_revision": 1,
        "objective": "Correct the answer and observe the configured focused check",
        "workflow": "bounded-change",
        "changes": [{"path": "answer.txt", "before_sha256": sha256(b"before"), "content": "after"}],
        "checks": [{"name": "focused", "inputs": ["check.py", "dependency.txt"]}],
        **updates,
    }


def approved(project, payload=None):
    prepared = project.prepare_task(payload or task_payload())
    return project.approve_task(prepared["task_id"], prepared["proposal_revision"],
                                prepared["proposal_digest"])


def test_preflight_is_diagnostic_only_and_keeps_v1_reports_readable(project, monkeypatch):
    monkeypatch.setattr(local, "execute", lambda *_: pytest.fail("premature effect"))
    initial = {p: p.read_bytes() for p in project.workspace.rglob("*") if p.is_file()}
    report = project.prepare_task(task_payload())
    readiness = report["readiness"]
    assert readiness == {
        "proposal": "verified", "reservation": "not_required", "environment": "unknown",
        "checks": [{"position": 1, "configured": "verified", "executable": "available",
                    "inputs": "verified"}],
    }
    assert sys.executable not in json.dumps(readiness) and "check.py" not in json.dumps(readiness)
    assert report["status"] == "pending_approval" and report["approval"] is None
    assert not report["current_verification"]["valid"]
    assert project.task_status("fix-answer", 1, view="compact")["readiness"] == readiness
    assert {p: p.read_bytes() for p in project.workspace.rglob("*") if p.is_file()} == initial
    del report["readiness"]
    assert validate("task", report) == report


def test_preflight_missing_executable_blocks_approval_without_writing(project):
    manifest = project.workspace / ".aag/project.yaml"
    manifest.write_text(manifest.read_text(encoding="utf-8").replace(
        "{python}", "aag-27-missing-executable-never-installed"), encoding="utf-8")
    prepared = project.prepare_task(task_payload())
    assert prepared["readiness"]["checks"] == [
        {"position": 1, "configured": "verified", "executable": "unavailable", "inputs": "verified"}]
    assert "check_unavailable" in prepared["current_verification"]["reasons"]
    with pytest.raises(GovernanceError) as exc:
        project.approve_task("fix-answer", 1, prepared["proposal_digest"])
    assert "check_unavailable" in str(exc.value)
    assert project.task_status("fix-answer", 1)["approval"] is None
    assert (project.workspace / "answer.txt").read_bytes() == b"before"


def test_preflight_reports_current_reservation_separately_from_proposal(project):
    initial = project.prepare_task(task_payload())

    def guard(method, inputs):
        assert method == "approve_task" and inputs == {"task_id": "fix-answer", "proposal_revision": 1}
        if issue:
            raise GovernanceError(issue, "private detail")

    project.work_guard = guard
    for issue, state in ((None, "verified"), ("reservation_expired", "expired"),
                         ("reservation_stale", "unavailable"), ("database_changed", "unknown")):
        report = project.task_status("fix-answer", 1)
        assert report["proposal_digest"] == initial["proposal_digest"]
        assert report["readiness"]["reservation"] == state and report["approval"] is None
        assert "private detail" not in json.dumps(report["readiness"])


def test_preflight_missing_input_and_configured_check_are_distinct(project):
    path = project.workspace / "dependency.txt"
    original = path.read_bytes()
    path.unlink()
    with pytest.raises(GovernanceError) as exc:
        project.prepare_task(task_payload())
    assert exc.value.code == "task_input_missing"
    path.write_bytes(original)
    with pytest.raises(GovernanceError) as exc:
        project.prepare_task(task_payload(checks=[{"name": "absent", "inputs": ["check.py"]}]))
    assert exc.value.code == "check_not_configured"
    project.prepare_task(task_payload())
    path.unlink()
    report = project.task_status("fix-answer", 1)
    assert report["readiness"]["checks"][0]["inputs"] == "missing"
    assert report["status"] == "stale" and report["approval"] is None


def test_preflight_rechecks_executable_before_write_and_keeps_approval(project, monkeypatch):
    receipt = approved(project)
    with monkeypatch.context() as patch:
        patch.setattr(local, "command_available", lambda *_: False)
        changed = project.execute_task("fix-answer", 1)
        assert changed["status"] == "stale" and changed["approval"] == receipt["approval"]
        assert changed["runs"] == receipt["runs"]
        assert (project.workspace / "answer.txt").read_bytes() == b"before"
        assert not (project.workspace / "executions.txt").exists()
        patch.setattr(local, "command_available", lambda *_: None)
        uncertain = project.task_status("fix-answer", 1)
        assert uncertain["status"] == "ready"
        assert uncertain["readiness"]["checks"][0]["executable"] == "unknown"
    assert project.execute_task("fix-answer", 1)["status"] == "completed"
    monkeypatch.setattr(local, "command_available", lambda *_: False)
    assert project.task_status("fix-answer", 1)["current_verification"]["valid"]


@pytest.mark.skipif(os.name != "nt", reason="Windows process search")
def test_preflight_windows_search_includes_parent_and_system_without_path(project, monkeypatch):
    monkeypatch.chdir(project.workspace)
    monkeypatch.setenv("PATH", os.environ["SystemRoot"])
    monkeypatch.setattr(local, "execute", lambda *_: pytest.fail("premature effect"))
    assert shutil.which("python.exe") is None
    assert local.command_available(project.workspace, "cmd") is True
    assert local.command_available(project.workspace, "aag-27-missing-executable-never-installed") is False
    manifest = project.workspace / ".aag/project.yaml"
    manifest.write_text(manifest.read_text(encoding="utf-8").replace(
        "{python}", "python.exe"), encoding="utf-8")
    report = project.prepare_task(task_payload())
    assert report["status"] == "pending_approval" and report["approval"] is None
    assert report["readiness"]["checks"][0]["executable"] == "available"
    assert not (project.workspace / "executions.txt").exists()


def test_preflight_executable_search_respects_child_working_directory(tmp_path, monkeypatch):
    root = tmp_path / "target"
    root.mkdir()
    tool = root / "tool"
    tool.write_bytes(b"not a real command")
    tool.chmod(0o700)
    monkeypatch.chdir(tmp_path)
    if os.name == "nt":
        # CreateProcess resolves relative names in the parent, not the requested child cwd.
        assert local.command_available(root, r".\tool.exe") is None
    else:
        assert local.command_available(root, "./tool") is True
        monkeypatch.setenv("PATH", ".")
        assert local.command_available(root, "tool") is True


def test_lost_control_invalidates_all_children_before_group_approval(project):
    task = project.prepare_task(task_payload())
    controls = tuple(c for c in project.host.controls if c != "command_allowlist")
    project.host = replace(project.host, controls=controls)
    with pytest.raises(GovernanceError) as denied:
        project.approve_task("fix-answer", 1, task["proposal_digest"])
    assert denied.value.code == "operation_denied"
    current = project.task_status("fix-answer", 1)
    assert current["approval"] is None
    assert all(entry["run"]["authorization"] is None for entry in current["runs"])
    assert all(entry["run"]["status"] == "pending_approval" for entry in current["runs"])


def completed(project):
    approved(project)
    return project.execute_task("fix-answer", 1)


def test_one_approval_executes_frozen_operations_and_binds_observed_checks(project):
    proposal = project.prepare_task(task_payload())
    assert proposal["status"] == "pending_approval"
    assert proposal["completion"] is None
    assert [item["path"] for item in proposal["proposal"]["input_manifest"]["files"]] == [
        ".aag/project.yaml", "answer.txt", "check.py", "dependency.txt",
    ]
    ready = project.approve_task("fix-answer", 1, proposal["proposal_digest"])
    assert ready["status"] == "ready"
    for report in (proposal, ready):
        verification = report["current_verification"]
        assert verification["manifest"] == proposal["proposal"]["input_manifest"]
        assert verification["valid"] is False
        assert "completion_not_recorded" in verification["reasons"]
        assert "task_inputs_changed" not in verification["reasons"]
    approval_id = ready["approval"]["authorization_id"]
    assert {item["run"]["authorization"]["authorization_id"] for item in ready["runs"]} == {approval_id}
    assert len({item["run"]["request_digest"] for item in ready["runs"]}) == 2
    result = project.execute_task("fix-answer", 1)
    assert result["status"] == "completed"
    assert result["current_verification"]["valid"] is True
    assert result["current_verification"]["manifest"] == proposal["proposal"]["expected_manifest"]
    assert validate("task", result) == result
    check = result["runs"][1]["run"]["result"]["verification"]["task_inputs"]
    assert check["before"] == check["after"] == result["proposal"]["expected_manifest"]
    assert check["binding"]["proposal_digest"] == result["proposal_digest"]
    assert result["completion"]["run_ids"] == [item["run"]["run_id"] for item in result["runs"]]


def test_unapproved_or_wrong_digest_cannot_apply_a_task(project):
    project.prepare_task(task_payload())
    with pytest.raises(GovernanceError) as caught:
        project.execute_task("fix-answer", 1)
    assert caught.value.code == "task_approval_required"
    with pytest.raises(GovernanceError) as caught:
        project.approve_task("fix-answer", 1, "0" * 64)
    assert caught.value.code == "approval_digest_mismatch"
    assert (project.workspace / "answer.txt").read_text() == "before"
    assert project.task_status("fix-answer", 1)["approval"] is None


@pytest.mark.parametrize("field,value", [("authorization", {"approved": True}), ("approval", True),
                                         ("completion", {"verified": True}), ("allow_all", True)])
def test_model_cannot_inject_task_authority_or_completion(project, field, value):
    with pytest.raises(GovernanceError):
        project.prepare_task(task_payload(**{field: value}))
    assert (project.workspace / "answer.txt").read_text() == "before"


def test_child_operations_cannot_bypass_task_coordination_via_legacy_api(project):
    ready = approved(project)
    for entry in ready["runs"]:
        run = entry["run"]
        for operation in (lambda: project.approve(run["run_id"], run["request_digest"]),
                          lambda: project.execute(run["run_id"])):
            with pytest.raises(GovernanceError) as caught:
                operation()
            assert caught.value.code == "task_operation_managed"
    assert (project.workspace / "answer.txt").read_text() == "before"


@pytest.mark.parametrize("path", ["answer.txt", "check.py", "dependency.txt", ".aag/project.yaml"])
def test_changed_inputs_before_approval_require_new_proposal(project, path):
    proposal = project.prepare_task(task_payload())
    target = project.workspace / path
    target.write_text(target.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8")
    with pytest.raises(GovernanceError) as caught:
        project.approve_task("fix-answer", 1, proposal["proposal_digest"])
    assert caught.value.code in {"task_context_changed", "task_inputs_changed"}
    assert project.task_status("fix-answer", 1)["status"] == "stale"
    assert project.task_status("fix-answer", 1)["approval"] is None


def test_changed_test_after_approval_prevents_the_write(project):
    approved(project)
    (project.workspace / "check.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
    result = project.execute_task("fix-answer", 1)
    assert result["status"] == "stale"
    assert (project.workspace / "answer.txt").read_text() == "before"
    assert all(item["run"]["status"] == "ready" for item in result["runs"])


def test_unmediated_change_to_proposed_content_is_drift_before_apply(project):
    project.prepare_task(task_payload())
    (project.workspace / "answer.txt").write_text("after", encoding="utf-8")
    report = project.task_status("fix-answer", 1)
    assert report["status"] == "stale"
    assert report["current_verification"]["manifest"] == report["proposal"]["expected_manifest"]
    assert "task_inputs_changed" in report["current_verification"]["reasons"]
    assert report["current_verification"]["valid"] is False
    assert report["completion"] is None


@pytest.mark.parametrize("path", ["answer.txt", "check.py", "dependency.txt", ".aag/project.yaml"])
def test_later_edit_invalidates_current_completion_without_erasing_history(project, path):
    original = completed(project)
    target = project.workspace / path
    target.write_text(target.read_text(encoding="utf-8") + "\n# edited later\n", encoding="utf-8")
    current = project.task_status("fix-answer", 1)
    assert current["status"] == "stale"
    assert current["current_verification"]["valid"] is False
    assert "task_inputs_changed" in current["current_verification"]["reasons"]
    assert current["completion"] == original["completion"]
    assert project.execute_task("fix-answer", 1)["status"] == "stale"
    assert (project.workspace / "executions.txt").read_text() == "x"


def test_unreadable_inputs_invalidate_without_claiming_change(project, monkeypatch):
    original = completed(project)

    def unavailable(path):
        raise OSError("cannot observe inputs")

    with monkeypatch.context() as patch:
        patch.setattr("aag.adapters.evidence.manifest.read_bounded", unavailable)
        report = project.task_status("fix-answer", 1)
    verification = report["current_verification"]
    assert report["status"] == "stale" and report["completion"] == original["completion"]
    assert verification["manifest"] is None and verification["valid"] is False
    assert verification["reasons"] == ["inputs_unavailable"]
    assert project.task_status("fix-answer", 1)["current_verification"]["valid"] is True
    assert (project.workspace / "executions.txt").read_text() == "x"


def test_missing_manifest_without_context_reasons_fails_closed(project):
    report = completed(project)
    status, reasons = current_verification(
        report, report["runs"], None, [],
        workspace_binding=project.store.evidence_scope(), unresolved=False,
    )
    assert status == "stale" and reasons == ["inputs_unavailable"]


def test_failed_check_never_completes_or_repeats_terminal_effects(project):
    (project.workspace / "check.py").write_text("raise SystemExit(7)\n", encoding="utf-8")
    ready = approved(project)
    result = project.execute_task("fix-answer", 1)
    assert result["status"] == "failed" and result["completion"] is None
    assert [item["run"]["status"] for item in result["runs"]] == ["succeeded", "failed"]
    repeated = project.execute_task("fix-answer", 1)
    assert [item["run"]["revision"] for item in repeated["runs"]] == [item["run"]["revision"] for item in result["runs"]]
    assert project.approve_task("fix-answer", 1, ready["proposal_digest"])["status"] == "failed"


def test_all_mandatory_checks_must_pass_and_later_checks_do_not_run_after_failure(project):
    (project.workspace / "second.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
    config_path = project.workspace / ".aag/project.yaml"
    config = yaml.safe_load(config_path.read_text())
    config["checks"]["second"] = {"argv": ["{python}", "-B", "second.py"]}
    config_path.write_text(yaml.safe_dump(config))
    payload = task_payload()
    payload["checks"].append({"name": "second", "inputs": ["second.py"]})
    (project.workspace / "check.py").write_text("raise SystemExit(1)\n")
    approved(project, payload)
    result = project.execute_task("fix-answer", 1)
    assert [item["run"]["status"] for item in result["runs"]] == ["succeeded", "failed", "ready"]
    assert result["completion"] is None


def test_check_that_changes_inputs_cannot_claim_verified_content_even_if_restored_later(project):
    (project.workspace / "check.py").write_text(
        "from pathlib import Path\nPath('dependency.txt').write_text('changed in check')\n", encoding="utf-8",
    )
    approved(project)
    result = project.execute_task("fix-answer", 1)
    assert result["status"] == "stale" and result["completion"] is None
    assert all(item["run"]["status"] == "succeeded" for item in result["runs"])
    (project.workspace / "dependency.txt").write_text("declared dependency", encoding="utf-8")
    restored = project.execute_task("fix-answer", 1)
    assert restored["status"] == "incomplete"
    assert "check_input_mismatch:1" in restored["current_verification"]["reasons"]
    assert restored["completion"] is None


def test_uncertain_write_reconciles_bytes_then_resumes_without_replaying_write(project, monkeypatch):
    approved(project)
    execute = local.execute
    counts = {"write": 0, "execute": 0}

    def interrupted(root, request, temporary):
        counts[request.effect] += 1
        result = execute(root, request, temporary)
        if request.effect == "write":
            raise OSError("crash after observed bytes")
        return result

    monkeypatch.setattr(local, "execute", interrupted)
    assert project.execute_task("fix-answer", 1)["status"] == "needs_reconciliation"
    reconciled = project.reconcile_task("fix-answer", 1)
    assert reconciled["completion"] is None
    result = project.execute_task("fix-answer", 1)
    assert result["status"] == "completed"
    assert counts == {"write": 1, "execute": 1}


def test_manual_resolution_of_check_is_not_execution_evidence(project, monkeypatch):
    approved(project)
    execute = local.execute

    def interrupted(root, request, temporary):
        if request.effect == "execute":
            raise OSError("unknown command outcome")
        return execute(root, request, temporary)

    monkeypatch.setattr(local, "execute", interrupted)
    pending = project.execute_task("fix-answer", 1)
    check = pending["runs"][1]["run"]
    assert check["status"] == "needs_reconciliation"
    project.resolve(check["run_id"], check["request_digest"], "succeeded", "Operator reports success")
    result = project.execute_task("fix-answer", 1)
    assert result["status"] == "incomplete" and result["completion"] is None
    assert "check_not_observed:1" in result["current_verification"]["reasons"]


def test_interruption_after_checks_can_finalize_without_reexecution(project, tmp_path, monkeypatch):
    approved(project)
    with monkeypatch.context() as patch:
        def crash(*_args, **_kwargs):
            raise OSError("interrupted before aggregate completion")
        patch.setattr(project.store, "record_task_completion", crash)
        with pytest.raises(OSError):
            project.execute_task("fix-answer", 1)
    assert project.task_status("fix-answer", 1)["completion"] is None
    reopened = GovernanceService(project.workspace, runtime_dir=tmp_path / "runtime")
    result = reopened.execute_task("fix-answer", 1)
    assert result["status"] == "completed"
    assert (project.workspace / "executions.txt").read_text() == "x"


def test_proposal_identity_is_idempotent_but_revisions_do_not_reuse_approval(project):
    first = approved(project)
    assert project.prepare_task(task_payload())["runs"] == first["runs"]
    with pytest.raises(GovernanceError) as caught:
        project.prepare_task(task_payload(objective="Changed objective"))
    assert caught.value.code == "idempotency_conflict"
    second = project.prepare_task(task_payload(proposal_revision=2))
    assert second["approval"] is None and second["status"] == "pending_approval"
    assert project.task_status("fix-answer", 1)["status"] == "superseded"
    with pytest.raises(GovernanceError) as caught:
        project.execute_task("fix-answer", 1)
    assert caught.value.code == "task_superseded"
    assert {item["run"]["run_id"] for item in first["runs"]}.isdisjoint(
        item["run"]["run_id"] for item in second["runs"])


def test_repeated_prepare_and_execute_after_completion_do_not_refresh_old_evidence(project):
    original = completed(project)
    repeated = project.prepare_task(task_payload())
    assert repeated["completion"] == original["completion"]
    assert project.execute_task("fix-answer", 1)["completion"] == original["completion"]
    assert (project.workspace / "executions.txt").read_text() == "x"


def test_new_file_is_part_of_the_predicted_and_observed_manifest(project):
    (project.workspace / "check.py").write_text(
        "from pathlib import Path\nassert Path('created.txt').read_text() == 'new'\n", encoding="utf-8",
    )
    payload = task_payload(changes=[{"path": "created.txt", "before_sha256": None, "content": "new"}])
    proposal = approved(project, payload)
    before = {item["path"]: item for item in proposal["proposal"]["input_manifest"]["files"]}
    assert before["created.txt"]["exists"] is False
    result = project.execute_task("fix-answer", 1)
    assert result["status"] == "completed"
    assert (project.workspace / "created.txt").read_text() == "new"


@pytest.mark.parametrize("changes", [
    {"checks": []}, {"proposal_revision": True}, {"proposal_revision": 1.0},
    {"proposal_revision": 9223372036854775808},
    {"checks": [{"name": "focused", "inputs": ["missing.py"]}]},
    {"checks": [{"name": "focused", "inputs": ["../outside.py"]}]},
    {"changes": [{"path": "AGENTS.md", "before_sha256": None, "content": "new rules"}]},
])
def test_invalid_or_protected_tasks_fail_before_any_effect(project, changes):
    with pytest.raises(GovernanceError):
        project.prepare_task(task_payload(**changes))
    assert (project.workspace / "answer.txt").read_text() == "before"


@pytest.mark.parametrize("field,value", [("task_id", "other-task"), ("proposal_revision", 99),
                                         ("proposal_digest", "0" * 64), ("manifest_digest", "0" * 64)])
def test_successful_check_from_different_binding_cannot_satisfy_completion(project, field, value):
    report = completed(project)
    entries = copy.deepcopy(report["runs"])
    entries[1]["run"]["result"]["verification"]["task_inputs"]["binding"][field] = value
    reasons = completion_reasons(report, entries, workspace_binding=project.store.evidence_scope())
    assert "check_input_mismatch:1" in reasons


def test_missing_or_foreign_operation_is_not_adopted_as_task_evidence(project):
    report = completed(project)
    scope = project.store.evidence_scope()
    assert completion_reasons(report, report["runs"][:1], workspace_binding=scope) == ["task_operation_count_mismatch"]
    entries = copy.deepcopy(report["runs"])
    entries[1]["run"]["request"]["request_id"] = "a-different-operation"
    assert "operation_binding_mismatch:1" in completion_reasons(report, entries, workspace_binding=scope)


def test_completion_cannot_validate_initial_files_when_apply_is_not_successful(project):
    report = completed(project)
    entries = copy.deepcopy(report["runs"])
    entries[0]["run"]["status"] = "ready"
    status, reasons = current_verification(
        report, entries, report["proposal"]["input_manifest"], [],
        workspace_binding=project.store.evidence_scope(), unresolved=False,
    )
    assert status == "incomplete"
    assert "operation_not_succeeded:0" in reasons
    assert "completion_binding_mismatch" in reasons
