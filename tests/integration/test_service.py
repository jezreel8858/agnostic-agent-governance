"""Material lifecycle/authorization/file-effect risks through the real local adapter."""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from aag.adapters.evidence.filesystem import sha256
from aag.adapters.execution import local
from aag.application.project import initialize
from aag.application.service import GovernanceService
from aag.domain.errors import GovernanceError


@pytest.fixture
def project(tmp_path):
    workspace = tmp_path / "projeto com acentos ç"
    workspace.mkdir()
    (workspace / "answer.txt").write_text("before", encoding="utf-8")
    initialize(workspace)
    return GovernanceService(workspace, runtime_dir=tmp_path / "runtime")


def request(effect="write", request_id="operation-1"):
    return {"schema_version": "1", "request_id": request_id,
            "capability": "workspace." + effect, "effect": effect,
            "targets": ["answer.txt"], "parameters": {} if effect == "read" else {"changes": [{
                "path": "answer.txt", "before_sha256": sha256(b"before"), "content": "after",
            }]}}


def approve(project, payload=None):
    run = project.prepare(payload or request())
    return project.approve(run["run_id"], run["request_digest"])


def test_read_is_ready_and_never_receives_write_authorization(project):
    run = project.prepare(request("read"))
    assert run["status"] == "ready" and run["authorization"] is None
    done = project.execute(run["run_id"])
    assert done["status"] == "succeeded"
    assert done["result"]["evidence"][0]["content"] == "before"
    assert (project.workspace / "answer.txt").read_text(encoding="utf-8") == "before"


def test_write_requires_exact_approval_then_replays_without_a_second_effect(project):
    run = project.prepare(request())
    assert run["status"] == "pending_approval"
    with pytest.raises(GovernanceError, match="pending_approval"):
        project.execute(run["run_id"])
    with pytest.raises(GovernanceError) as caught:
        project.approve(run["run_id"], "0" * 64)
    assert caught.value.code == "approval_digest_mismatch"
    project.approve(run["run_id"], run["request_digest"])
    done = project.execute(run["run_id"])
    assert done["status"] == "succeeded"
    assert done["result"]["verification"]["tests_executed"] is False
    assert project.execute(run["run_id"])["revision"] == done["revision"]
    assert (project.workspace / "answer.txt").read_text(encoding="utf-8") == "after"


def test_same_id_is_idempotent_but_changed_content_conflicts(project):
    run = project.prepare(request())
    assert project.prepare(request())["run_id"] == run["run_id"]
    altered = request()
    altered["parameters"]["changes"][0]["content"] = "unexpected"
    with pytest.raises(GovernanceError) as caught:
        project.prepare(altered)
    assert caught.value.code == "idempotency_conflict"


def test_changed_project_config_invalidates_approval(project):
    run = approve(project)
    path = project.workspace / ".aag" / "project.yaml"
    path.write_text(path.read_text(encoding="utf-8") + "\n# changed after approval\n", encoding="utf-8")
    with pytest.raises(GovernanceError) as caught:
        project.execute(run["run_id"])
    assert caught.value.code == "project_changed"
    assert (project.workspace / "answer.txt").read_text(encoding="utf-8") == "before"


def test_changed_preimage_cannot_be_overwritten(project):
    run = approve(project)
    (project.workspace / "answer.txt").write_text("human edit", encoding="utf-8")
    result = project.execute(run["run_id"])
    assert result["status"] == "needs_reconciliation"
    assert (project.workspace / "answer.txt").read_text(encoding="utf-8") == "human edit"
    assert project.reconcile(run["run_id"])["reconciliation"]["outcome"] == "unknown"


def test_crash_after_effect_reconciles_from_bytes_without_reexecution(project, monkeypatch):
    run = approve(project)
    original = local.execute

    def effect_then_fail(*args):
        original(*args)
        raise OSError("simulated crash after the write")

    monkeypatch.setattr(local, "execute", effect_then_fail)
    interrupted = project.execute(run["run_id"])
    assert interrupted["status"] == "needs_reconciliation"
    recovered = project.reconcile(run["run_id"])
    assert recovered["status"] == "succeeded"
    assert recovered["result"]["verification"]["kind"] == "reconciled_content_sha256"


def test_uncertain_operation_blocks_other_execution_until_operator_resolution(project, monkeypatch):
    first = approve(project)

    def fail(*_args):
        raise OSError("interrupted before observation")

    monkeypatch.setattr(local, "execute", fail)
    project.execute(first["run_id"])
    second = project.prepare(request("read", "read-2"))
    with pytest.raises(GovernanceError) as caught:
        project.execute(second["run_id"])
    assert caught.value.code == "workspace_busy"
    resolved = project.resolve(first["run_id"], first["request_digest"], "failed", "Verified no effects")
    assert resolved["result"]["verification"]["independently_verified"] is False


def test_active_running_cannot_be_reconciled_by_agent_api(project):
    run = approve(project)
    project.store.advance(run["run_id"], run["revision"], "running")
    with pytest.raises(GovernanceError) as caught:
        project.reconcile(run["run_id"])
    assert caught.value.code == "execution_may_be_active"


def test_changes_must_match_the_approved_targets(project):
    payload = request()
    payload["parameters"]["changes"][0]["path"] = "elsewhere.txt"
    payload["parameters"]["changes"][0]["before_sha256"] = None
    with pytest.raises(GovernanceError) as caught:
        project.prepare(payload)
    assert caught.value.code == "change_scope_mismatch"


def test_create_only_will_not_overwrite_a_concurrent_creator(project, monkeypatch):
    payload = request()
    payload["targets"] = ["new.txt"]
    payload["parameters"]["changes"] = [{"path": "new.txt", "before_sha256": None, "content": "mine"}]
    run = approve(project, payload)
    original_open = os.open
    target = project.workspace / "new.txt"

    def concurrent_open(path, flags, *args, **kwargs):
        if Path(path) == target and flags & os.O_EXCL:
            target.write_text("theirs", encoding="utf-8")
        return original_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", concurrent_open)
    outcome = project.execute(run["run_id"])
    assert outcome["status"] == "needs_reconciliation"
    assert target.read_text(encoding="utf-8") == "theirs"


def test_named_check_binds_exact_argv_before_approval(project):
    config_path = project.workspace / ".aag" / "project.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    config["checks"] = {"focused": {"argv": ["{python}", "-c", "print('verified')"], "timeout_seconds": 10}}
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    payload = {"schema_version": "1", "request_id": "check-1", "capability": "process.execute",
               "effect": "execute", "targets": ["answer.txt"], "parameters": {"check": "focused"}}
    run = project.prepare(payload)
    assert run["status"] == "pending_approval"
    assert run["request"]["parameters"]["argv"][0] == sys.executable
    forged = copy.deepcopy(run["request"])
    forged["request_id"] = "forged"
    forged["parameters"]["argv"] = ["unapproved"]
    with pytest.raises(GovernanceError) as caught:
        project.prepare(forged)
    assert caught.value.code == "check_configuration_mismatch"
    project.approve(run["run_id"], run["request_digest"])
    done = project.execute(run["run_id"])
    assert done["status"] == "succeeded"
    assert done["result"]["verification"]["process_sandbox"] is False
    assert "verified" in done["result"]["evidence"][0]["output"]


def test_protected_file_can_be_read_but_not_mutated(project):
    (project.workspace / "AGENTS.md").write_text("rules", encoding="utf-8")
    payload = request("read")
    payload["targets"] = ["AGENTS.md"]
    assert project.prepare(payload)["status"] == "ready"
    payload = request(request_id="protected-write")
    payload["targets"] = ["AGENTS.md"]
    payload["parameters"]["changes"] = [{"path": "AGENTS.md", "before_sha256": sha256(b"rules"), "content": "bypass"}]
    with pytest.raises(GovernanceError) as caught:
        project.prepare(payload)
    assert caught.value.code == "operation_denied"


def test_cli_executes_installed_interface_outside_the_repository(project, tmp_path):
    payload = tmp_path / "read.json"
    payload.write_text(json.dumps(request("read")), encoding="utf-8")
    command = [sys.executable, "-m", "aag", "--workspace", str(project.workspace),
               "--runtime-dir", str(tmp_path / "cli-runtime"), "prepare", "--file", str(payload)]
    response = subprocess.run(command, cwd=tmp_path, check=True, capture_output=True, text=True)
    assert json.loads(response.stdout)["status"] == "ready"


def test_runtime_inside_workspace_is_rejected(project):
    with pytest.raises(GovernanceError) as caught:
        GovernanceService(project.workspace, runtime_dir=project.workspace / "runtime")
    assert caught.value.code == "runtime_inside_workspace"


def test_dangling_config_symlink_is_rejected_without_recursion(tmp_path):
    workspace = tmp_path / "linked"
    (workspace / ".aag").mkdir(parents=True)
    target = workspace / ".aag" / "project.yaml"
    try:
        target.symlink_to(workspace / "missing")
    except (OSError, NotImplementedError):
        pytest.skip("Native symlinks unavailable to this CI account")
    with pytest.raises(GovernanceError) as caught:
        initialize(workspace)
    assert caught.value.code == "project_config_link_rejected"
