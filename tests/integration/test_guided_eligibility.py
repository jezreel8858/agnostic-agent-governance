"""Eligibility must not recommend scopes unavailable to the evidence operation."""

import asyncio
import json
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest
import test_tasks
from test_evolution_continuity import complete
from test_plans import fact, plan

from aag.domain.errors import GovernanceError

project = test_tasks.project


def register(project, paths):
    tasks = [dict(plan()["tasks"][0], task_id=key, scope=scope) for key, scope in paths.items()]
    project.register_plan(plan(scope=sorted({p for scope in paths.values() for p in scope}), tasks=tasks))


def advice(project, focus=None):
    return project.plan_status("answer", task_id=focus, view="guidance")


def test_protected_task_is_not_the_recommendation(project):
    register(project, {"a": ["AGENTS.md"], "b": ["answer.txt"]})
    result = advice(project)
    assert result["next_task_id"] == "a"  # Original dependency-only selector.
    assert result["selected_task_id"] == "b"
    assert result["available_task_ids"] == ["b"]
    assert result["tasks"][0]["unavailable"] == "protected_target"
    focused = advice(project, "a")
    assert focused["recommendation"]["reason_code"] == "protected_target"
    assert focused["risk"]["profile"] == "high"
    assert focused["recommendation"]["action"] != "implement_within_scope"
    with pytest.raises(GovernanceError) as denied:
        project.record_plan(fact(task_id="a"))
    assert denied.value.code == "protected_target"


def test_missing_leaf_is_eligible_but_real_reads_still_require_existing_files(project):
    register(project, {"new": ["new.py"], "parent": ["missing/new.py"],
                       "invalid": ["dependency.txt/child"], "ok": ["answer.txt"]})
    report = advice(project)
    assert report["available_task_ids"] == ["new", "ok"]
    assert report["recommendation"]["reason_code"] == "planned_creation"
    assert report["tasks"][1]["reason_code"] == "observation_unavailable"
    assert report["tasks"][2]["unavailable"] == "invalid_target_parent"
    reference = project.plan_status("answer", view="handoff", task_id="new")
    checked = project.plan_status("answer", view="handoff", handoff=reference)
    assert checked["status"] == "current"
    assert checked["guidance"]["recommendation"]["reason_code"] == "planned_creation"
    assert not (project.workspace / "new.py").exists()
    request = {"schema_version": "1", "request_id": "read-new", "capability": "workspace.read",
               "effect": "read", "targets": ["new.py"], "parameters": {}}
    for operation in (lambda: project.prepare(request), lambda: project.record_plan(fact(task_id="new"))):
        with pytest.raises(GovernanceError) as error:
            operation()
        assert error.value.code == "target_missing"
    (project.workspace / "new.py").write_bytes(b"content")
    now = project.plan_status("answer", view="handoff", handoff=reference)
    assert "observations_changed" in now["changes"]
    assert now["guidance"]["recommendation"]["reason_code"] == "implementation_pending"


@pytest.mark.parametrize("approval_required", [False, True])
def test_read_denial_is_not_prospective_access(project, monkeypatch, approval_required):
    register(project, {"first": ["answer.txt"], "second": ["future.py"]})
    if approval_required:
        context = project._operations.context()
        policy = replace(context.policy, approval_effects=(*context.policy.approval_effects, "read"))
        monkeypatch.setattr(project._operations, "context", lambda: replace(context, policy=policy))
    else:
        project.host = replace(project.host, controls=())
    monkeypatch.setattr(project._operations, "observe", lambda _: pytest.fail("Read without authorization"))
    result = advice(project)
    assert result["available_task_ids"] == []
    assert result["recommendation"]["reason_code"] == "operation_denied"
    assert result["risk"]["profile"] == "high"
    assert all(row["unavailable"] == "operation_denied" for row in result["tasks"])


def test_observation_failure_is_seen_before_selection_and_shared_with_handoff(project, monkeypatch):
    register(project, {"first": ["answer.txt"], "second": ["dependency.txt"],
                       "third": ["dependency.txt", "check.py"]})
    observe = project._operations.observe
    seen = []

    def attempt(scope):
        seen.extend(scope)
        if "answer.txt" in scope:
            raise GovernanceError("target_unavailable", "Access denied")
        return observe(scope)

    monkeypatch.setattr(project._operations, "observe", attempt)
    reference = project.plan_status("answer", view="handoff")
    assert reference["task_id"] == "second"
    assert sorted(seen) == ["answer.txt", "check.py", "dependency.txt"]
    first = advice(project, "first")
    assert first["recommendation"]["reason_code"] == "observation_unavailable"
    assert first["tasks"][0]["unavailable"] == "target_unavailable"
    assert first["risk"]["profile"] == "high"


def test_verified_manifest_avoids_duplicate_reads_but_never_grants_access(project, monkeypatch):
    complete(project, dependencies=True)
    observe = project._operations.observe
    opened = []

    def capture(scope):
        opened.extend(scope)
        return observe(scope)

    monkeypatch.setattr(project._operations, "observe", capture)
    assert "dependent" in advice(project)["available_task_ids"]
    assert opened == ["other.txt"]
    opened.clear()
    project.host = replace(project.host, capabilities=tuple(
        name for name in project.host.capabilities if name != "workspace.read"
    ))
    denied = advice(project, "dependent")
    assert denied["recommendation"]["reason_code"] == "operation_denied"
    assert not opened


def test_cli_and_official_stdio_agree_after_scope_becomes_unavailable(project):
    pytest.importorskip("mcp")
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    register(project, {"first": ["AGENTS.md"], "second": ["answer.txt"],
                       "third": ["new.py"], "fourth": ["blocked.txt"]})
    (project.workspace / "blocked.txt").mkdir()
    base = project.workspace.parent
    config = base / "operator.toml"
    config.touch()
    args = ["-m", "aag", "--workspace", str(project.workspace),
            "--runtime-dir", str(project.paths.state.parent), "--config", str(config)]
    env = {"PYTHONPATH": os.pathsep.join(str(Path(p).resolve()) for p in sys.path),
           "PYTHONDONTWRITEBYTECODE": "1"}

    def run(*command):
        result = subprocess.run([sys.executable, *args, *command], cwd=base,
                                capture_output=True, env={**os.environ, **env}, timeout=60, check=True)
        return json.loads(result.stdout)

    cli = run("next", "answer")
    assert cli["selected_task_id"] == "second"
    assert cli["available_task_ids"] == ["second", "third"]
    assert [item["reason_code"] for item in cli["tasks"]] == [
        "protected_target", "implementation_pending", "planned_creation", "observation_unavailable",
    ]
    focused = run("explain", "answer", "--task-id", "first")
    params = StdioServerParameters(command=sys.executable, args=[*args, "mcp"], cwd=str(base), env=env)

    async def compare():
        async with stdio_client(params, errlog=sys.stderr) as streams, ClientSession(*streams) as client:
            await client.initialize()

            async def call(view, **selectors):
                reply = await client.call_tool("plan_status", {"plan_id": "answer", "view": view, **selectors})
                assert not reply.isError
                return reply.structuredContent

            assert await call("guidance") == cli
            assert await call("guidance", task_id="first") == focused
            reference = await call("handoff")
            assert reference["task_id"] == "second"
            source = project.workspace / "answer.txt"
            source.rename(project.workspace / "previous.txt")
            source.mkdir()
            changed = await call("handoff", handoff=reference)
            assert changed["status"] == "changed" and "observation_unavailable" in changed["changes"]
            assert changed["guidance"]["available_task_ids"] == ["third"]
            assert changed["guidance"]["recommendation"]["reason_code"] == "observation_unavailable"
            assert (await call("guidance"))["selected_task_id"] == "third"

    asyncio.run(compare())
