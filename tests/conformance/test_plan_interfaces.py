"""Portable handoff across CLI processes and official MCP stdio, without a host account."""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from aag.application.project import initialize
from aag.domain.serialization import canonical_digest
from aag.interfaces import cli

ENV = {"PYTHONPATH": str(Path(__file__).resolve().parents[2] / "src"), "PYTHONDONTWRITEBYTECODE": "1"}
REFERENCE = {"plan_id": "cache", "plan_revision": 1}
TASK = {
    "task_id": "replace", "objective": "Trocar o backend", "scope": ["cache.txt"],
    "acceptance_criteria": ["Usar Redis"], "validation": ["Conferir a configuração"],
    "review_required": True,
}
PLAN = {
    "schema_version": "1", **REFERENCE, "objective": "Migração de cache", "scope": TASK["scope"],
    "baseline": {"repository": "example", "revision": "v1"}, "decisions": ["Redis"],
    "tasks": [TASK], "acceptance_criteria": TASK["acceptance_criteria"], "validation": TASK["validation"],
}
IMPLEMENTATION = {
    "schema_version": "1", **REFERENCE, "task_id": "replace", "record_id": "impl",
    "kind": "implementation", "summary": "Backend alterado", "expected_version": 0,
    "declared_tests": ["unit tests passed"], "git_revision": "a" * 40,
}


@pytest.fixture
def project(tmp_path):
    workspace = tmp_path / "project"
    workspace.mkdir()
    initialize(workspace)
    (workspace / "cache.txt").write_bytes(b"before")
    config = tmp_path / "operator.toml"
    config.touch()
    (tmp_path / "plan.json").write_text(json.dumps(PLAN), encoding="utf-8")
    return ["--workspace", str(workspace), "--runtime-dir", str(tmp_path / "runtime"),
            "--config", str(config)]


def test_cli_plan_resumes_in_stdio_and_review_survives_the_server(tmp_path, project):
    pytest.importorskip("mcp")
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    command = [sys.executable, "-m", "aag", *project]
    params = StdioServerParameters(command=command[0], args=command[1:] + ["mcp"], env=ENV)
    source = tmp_path / "project" / "cache.txt"

    def run(*args):
        result = subprocess.run([*command, "plan", *args], cwd=tmp_path, env={**os.environ, **ENV},
                                capture_output=True, encoding="utf-8", timeout=20)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    registered = run("register", "--file", "plan.json")
    assert registered["plan_digest"] == canonical_digest(PLAN)

    async def scenario():
        async with stdio_client(params, errlog=sys.stderr) as (read, write), ClientSession(read, write) as client:
            await client.initialize()
            tools = {tool.name for tool in (await client.list_tools()).tools}
            assert {name for name in tools if name.startswith("plan_")} == {
                "plan_register", "plan_status", "plan_record", "plan_list",
            }
            for tool, arguments in [
                ("plan_register", {"plan": {**PLAN, "plan_id": "other", "approval": True}}),
                ("plan_status", {**REFERENCE, "plan_revision": True}),
                ("plan_status", {**REFERENCE, "task_id": "replace", "export": "json"}),
                ("plan_record", {"record": {**IMPLEMENTATION, "command": ["untrusted"]}}),
                ("plan_record", {"record": {**IMPLEMENTATION, "observed_check_runs": ["forged"]}}),
            ]:
                assert (await client.call_tool(tool, arguments)).isError

            async def call(tool, **arguments):
                response = await client.call_tool(tool, arguments)
                assert not response.isError, response.content
                return response.structuredContent

            assert await call("plan_register", plan=PLAN) == registered
            assert await call("plan_status", **REFERENCE, export="json") == PLAN
            markdown = await call("plan_status", **REFERENCE, export="markdown")
            assert registered["plan_digest"] in markdown["markdown"]
            pending = await call("plan_status", plan_id="cache")
            assert pending["version"] == 0 and pending["next_task_id"] == "replace"
            focus = await call("plan_status", **REFERENCE, task_id="replace")
            assert focus["task"] == TASK and "next_task_id" not in focus
            assert source.read_bytes() == b"before"
            # The host performs the change outside the runtime.
            source.write_bytes(b"redis://synthetic.local")
            recorded = await call("plan_record", record=IMPLEMENTATION)
            assert recorded["position"] == 1
            assert await call("plan_record", record=IMPLEMENTATION) == recorded
            return recorded["binding_digest"]

    binding = asyncio.run(asyncio.wait_for(scenario(), timeout=45))
    detail = run("status", "cache", "--plan-revision", "1", "--record-id", "impl")
    assert detail["git_revision_source"] == "declared"
    assert detail["record"]["observation"]["binding_digest"] == binding
    assert detail["tasks"][0]["state"] == "review_pending"
    assert detail["tasks"][0]["observed_check_runs"] == []
    assert "synthetic.local" not in json.dumps(detail)
    review = {
        "schema_version": "1", **REFERENCE, "task_id": "replace", "kind": "review",
        "expected_version": detail["version"], "record_id": "review", "implementation_id": "impl",
        "binding_digest": binding, "summary": "Configuração conferida", "verdict": "PASS",
        "origin": "other_session", "findings": [], "declared_tests": [], "limitations": ["No IDE"],
    }
    (tmp_path / "review.json").write_text(json.dumps(review), encoding="utf-8")
    assert run("record", "--file", "review.json")["position"] == 2
    status = run("status", "cache")
    assert status["version"] == 2 and status["next_task_id"] is None
    assert status["tasks"][0]["review"]["current"] is True
    assert status["tasks"][0]["review"]["independence"] == "unverified"
    source.write_bytes(b"later")
    stale = run("status", "cache", "--record-id", "review")
    assert stale["record"]["verdict"] == "PASS" and stale["record_current"] is False
    assert stale["tasks"][0]["implementation_current"] is False


def test_cli_register_record_and_export_without_optional_imports(tmp_path, project):
    program = """
import sys
sys.modules.update(mcp=None, httpx=None, notebooklm_tools=None)
from aag.interfaces.cli import main
for command in [
    ['register', '--file', 'plan.json'], ['record', '--file', 'progress.json'],
    ['status', 'cache', '--task-id', 'replace'], ['status', 'cache', '--export', 'json'],
    ['status', 'cache', '--export', 'markdown'],
]:
    if main([*sys.argv[1:], 'plan', *command]) != 0:
        raise SystemExit(1)
"""
    progress = {**IMPLEMENTATION, "kind": "progress", "record_id": "note", "pending": ["review"]}
    (tmp_path / "progress.json").write_text(json.dumps(progress), encoding="utf-8")
    result = subprocess.run([sys.executable, "-c", program, *project], cwd=tmp_path,
                            env={**os.environ, **ENV}, capture_output=True, encoding="utf-8", timeout=20)
    assert result.returncode == 0, result.stderr
    registered, recorded, focused, exported, markdown = result.stdout.split("\n", 4)
    assert json.loads(recorded)["position"] == 1
    assert json.loads(focused)["record_ids"] == ["note"]
    assert json.loads(exported) == PLAN
    assert markdown.startswith("# cache") and PLAN["objective"] in markdown
    assert json.loads(registered)["plan_digest"] in markdown


@pytest.mark.parametrize("arguments", [
    ["status", "cache", "--plan-revision", "0"], ["status", "cache", "--plan-revision", "1.5"],
    ["status", "cache", "--export", "../other"], ["register"], ["record"], ["execute", "cache"],
])
def test_invalid_plan_commands_cannot_reach_the_service(monkeypatch, arguments):
    monkeypatch.setattr(cli, "GovernanceService", lambda *a, **kw: pytest.fail("unexpected service"))
    with pytest.raises(SystemExit) as caught:
        cli.main(["plan", *arguments])
    assert caught.value.code == 2
