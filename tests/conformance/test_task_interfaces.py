"""Task entry points and real MCP transport, without a native vendor-host claim."""

import asyncio
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from aag.application.project import initialize
from aag.interfaces import cli


class RecordingTaskService:
    def __init__(self):
        self.calls = []
        self.result = {"schema_version": "1", "task_id": "bounded-task", "proposal_revision": 3,
                       "status": "pending_approval", "proposal_digest": "a" * 64,
                       "proposal": {"objective": "Frozen proposal"}, "runs": [],
                       "completion": None, "current_verification": {"valid": True, "reasons": []}}

    def prepare_task(self, payload):
        self.calls.append(("prepare_task", payload))
        return self.result

    def approve_task(self, task_id, proposal_revision, expected_digest):
        self.calls.append(("approve_task", task_id, proposal_revision, expected_digest))
        return self.result

    def task_status(self, task_id, proposal_revision):
        self.calls.append(("task_status", task_id, proposal_revision))
        return self.result

    def execute_task(self, task_id, proposal_revision):
        self.calls.append(("execute_task", task_id, proposal_revision))
        return self.result

    def reconcile_task(self, task_id, proposal_revision):
        self.calls.append(("reconcile_task", task_id, proposal_revision))
        return self.result


@pytest.mark.parametrize("command,method", [
    ("prepare", "prepare_task"), ("approve", "approve_task"), ("status", "task_status"),
    ("execute", "execute_task"), ("reconcile", "reconcile_task"),
])
def test_cli_task_commands_delegate_exact_inputs_and_preserve_evidence(
    tmp_path, monkeypatch, capsys, command, method,
):
    service = RecordingTaskService()
    construction = []

    def create(workspace, runtime_dir, config_file):
        construction.append((workspace, runtime_dir, config_file))
        return service

    monkeypatch.setattr(cli, "GovernanceService", create)
    runtime = tmp_path / "runtime"
    config = tmp_path / "operator.toml"
    args = ["--workspace", str(tmp_path), "--runtime-dir", str(runtime), "--config", str(config),
            "task", command]
    if command == "prepare":
        payload = {"schema_version": "1", "task_id": "bounded-task", "proposal_revision": 3}
        request_file = tmp_path / "request.json"
        request_file.write_text(json.dumps(payload), encoding="utf-8")
        args += ["--file", str(request_file)]
        expected_call = (method, payload)
    else:
        args += ["bounded-task", "--revision", "3"]
        expected_call = (method, "bounded-task", 3)
        if command == "approve":
            args += ["--digest", "a" * 64]
            expected_call += ("a" * 64,)
    assert cli.main(args) == 0
    assert construction == [(tmp_path.resolve(), runtime, config)]
    assert service.calls == [expected_call]
    assert json.loads(capsys.readouterr().out) == service.result


@pytest.mark.parametrize("command", ["approve", "status", "execute", "reconcile"])
@pytest.mark.parametrize("revision", [None, "0", "-1", "1.5"])
def test_cli_task_commands_reject_missing_or_nonpositive_revision_before_service(
    monkeypatch, command, revision,
):
    def unexpected_service(*args, **kwargs):
        pytest.fail("Invalid task arguments reached the application service")

    monkeypatch.setattr(cli, "GovernanceService", unexpected_service)
    args = ["task", command, "bounded-task"]
    if command == "approve":
        args += ["--digest", "a" * 64]
    if revision is not None:
        args += ["--revision", revision]
    with pytest.raises(SystemExit) as caught:
        cli.main(args)
    assert caught.value.code == 2


@pytest.mark.parametrize("status,exit_code", [
    ("pending_approval", 0), ("ready", 0), ("completed", 0), ("failed", 1),
    ("needs_reconciliation", 1), ("stale", 1), ("incomplete", 1), ("superseded", 1),
])
def test_cli_task_status_preserves_non_success_exit_signal(monkeypatch, capsys, status, exit_code):
    monkeypatch.setattr(cli, "_dispatch", lambda args: {"status": status})
    assert cli.main(["task", "status", "bounded-task", "--revision", "1"]) == exit_code
    assert json.loads(capsys.readouterr().out) == {"status": status}


def test_official_stdio_task_requires_exact_local_cli_approval(tmp_path):
    pytest.importorskip("mcp")
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    workspace = tmp_path / "project"
    workspace.mkdir()
    initialize(workspace)
    (workspace / "answer.txt").write_text("before", encoding="utf-8")
    (workspace / "verify.py").write_text(
        "from pathlib import Path\n"
        "assert Path('answer.txt').read_text(encoding='utf-8') == 'after'\n"
        "print('focused verification passed')\n",
        encoding="utf-8",
    )
    config_path = workspace / ".aag" / "project.yaml"
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    config["checks"] = {"focused": {"argv": ["{python}", "verify.py"], "timeout_seconds": 10}}
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    request = {
        "schema_version": "1", "task_id": "stdio-task", "proposal_revision": 1,
        "objective": "Replace the answer and run its explicit verification",
        "workflow": "bounded-change",
        "changes": [{"path": "answer.txt", "before_sha256": hashlib.sha256(b"before").hexdigest(),
                     "content": "after"}],
        "checks": [{"name": "focused", "inputs": ["verify.py"]}],
    }
    environment = {"PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src")}
    command = [sys.executable, "-m", "aag", "--workspace", str(workspace),
               "--runtime-dir", str(tmp_path / "runtime")]
    parameters = StdioServerParameters(command=command[0], args=command[1:] + ["mcp"],
                                       env=environment)

    def approve(digest):
        return subprocess.run(
            command + ["task", "approve", "stdio-task", "--revision", "1", "--digest", digest],
            capture_output=True, text=True, timeout=20, cwd=tmp_path,
            env={**os.environ, **environment},
        )

    async def scenario():
        async with stdio_client(parameters, errlog=sys.stderr) as (read, write):
            async with ClientSession(read, write) as client:
                await client.initialize()
                names = {tool.name for tool in (await client.list_tools()).tools}
                assert {"task_prepare", "task_status", "task_execute", "task_reconcile"} <= names
                assert not names & {"approve", "resolve", "task_approve", "task_resolve"}
                for field in ("authorization", "approval"):
                    injected = await client.call_tool("task_prepare", {"request": {
                        **request, field: {"actor": "model", "approved": True},
                    }})
                    assert injected.isError
                prepared = await client.call_tool("task_prepare", {"request": request})
                assert not prepared.isError
                task = prepared.structuredContent
                assert task["status"] == "pending_approval"
                reference = {"task_id": "stdio-task", "proposal_revision": 1}
                denied = await client.call_tool("task_execute", reference)
                assert denied.isError
                forged_approval = await client.call_tool("task_approve", {
                    **reference, "expected_digest": task["proposal_digest"],
                })
                assert forged_approval.isError
                assert (workspace / "answer.txt").read_text(encoding="utf-8") == "before"
                wrong = await asyncio.to_thread(approve, "0" * 64)
                assert wrong.returncode == 2, wrong.stdout + wrong.stderr
                pending = await client.call_tool("task_status", reference)
                assert pending.structuredContent["status"] == "pending_approval"
                approved = await asyncio.to_thread(approve, task["proposal_digest"])
                assert approved.returncode == 0, approved.stderr
                assert json.loads(approved.stdout)["status"] == "ready"
                executed = await client.call_tool("task_execute", reference)
                assert not executed.isError
                assert executed.structuredContent["status"] == "completed"
                assert executed.structuredContent["completion"] is not None
                assert executed.structuredContent["completion"]["proposal_digest"] == task["proposal_digest"]
                assert len(executed.structuredContent["completion"]["run_ids"]) == 2
                assert executed.structuredContent["current_verification"]["valid"] is True
                assert (workspace / "answer.txt").read_text(encoding="utf-8") == "after"
                status = await client.call_tool("task_status", reference)
                assert status.structuredContent["status"] == "completed"
                assert status.structuredContent["proposal_digest"] == task["proposal_digest"]
                reconciled = await client.call_tool("task_reconcile", reference)
                assert not reconciled.isError
                assert reconciled.structuredContent["status"] == "completed"

    asyncio.run(asyncio.wait_for(scenario(), timeout=45))
