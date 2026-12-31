"""Opt-in evidence coverage without broadening the original continuation contract."""

import asyncio
import json
import os
import subprocess
import sys

import pytest
import test_tasks
from test_evolution_continuity import governed
from test_plans import fact, plan, review

from aag.contracts.capabilities import PLAN_STATUS_VIEWS, tool_names
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError

project = test_tasks.project


def pair(project):
    legacy = project.plan_status("answer", view="resume")
    enriched = project.plan_status("answer", view="resume_with_reuse")
    assert "reuse" not in legacy
    assert validate("plan_resume", legacy) == enriched["resume"] == legacy
    assert validate("plan_resume_with_reuse", enriched) == enriched
    return enriched


def test_guided_and_fully_reported_resume_have_no_governed_coverage(project):
    project.register_plan(plan())
    pending = pair(project)
    assert pending["resume"]["next_task_id"] == "fix" and pending["reuse"] is None
    implementation = project.record_plan(fact())
    project.record_plan(review(implementation))
    done = pair(project)
    assert done["resume"]["next_task_id"] is None and done["reuse"] is None
    for field in ("reuse", "unknown"):
        invalid = {**pending["resume"], field: None}
        for kind, payload in (
            ("plan_resume", invalid), ("plan_resume_with_reuse", {**pending, "resume": invalid}),
        ):
            with pytest.raises(GovernanceError) as exc:
                validate(kind, payload)
            assert exc.value.code == "invalid_contract"
    for invalid in ({**pending, "unknown": True}, {**pending, "reuse": {}}, pending["resume"]):
        with pytest.raises(GovernanceError):
            validate("plan_resume_with_reuse", invalid)
    for selector in ({"task_id": "fix"}, {"record_id": "impl"}, {"export": "json"}):
        with pytest.raises(GovernanceError) as exc:
            project.plan_status("answer", view="resume_with_reuse", **selector)
        assert exc.value.code == "invalid_plan_selection"


def test_resume_can_locate_a_clean_review_in_a_new_revision_over_stdio(project):
    pytest.importorskip("mcp")
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    project.register_plan(plan())
    project.record_plan(fact())
    project.register_plan(plan(plan_revision=2))
    implementation = project.record_plan(fact(plan_revision=2, record_id="change"))
    project.record_plan(review(implementation, plan_revision=2, record_id="review", limitations=[]))
    expected = pair(project)["resume"]
    assert expected["resume_state"] == "reported" and expected["evidence"] is None
    ref, = expected["review_refs"]
    assert ref["task_id"] == "fix" and ref["record_id"] == "review"
    assert ref["current"] and ref["findings"] == ref["limitations"] == 0

    params = StdioServerParameters(
        command=sys.executable, cwd=str(project.workspace.parent),
        args=["-m", "aag", "--workspace", str(project.workspace),
              "--runtime-dir", str(project.paths.state.parent), "mcp"],
        env={"PYTHONPATH": os.pathsep.join(sys.path), "PYTHONDONTWRITEBYTECODE": "1"},
    )

    async def check():
        async with stdio_client(params, errlog=sys.stderr) as streams, ClientSession(*streams) as client:
            await client.initialize()
            response = await client.call_tool("plan_status", {"plan_id": "answer", "view": "resume"})
            assert not response.isError and response.structuredContent == expected
            resumed = response.structuredContent
            args = {"plan_id": resumed["plan_id"], "plan_revision": resumed["plan_revision"],
                    "record_id": resumed["review_refs"][0]["record_id"], "view": "full"}
            response = await client.call_tool("plan_status", args)
            assert not response.isError
            detail = response.structuredContent
            assert detail["plan_revision"] == 2 and detail["record_current"]
            assert detail["record"]["implementation_id"] == implementation["record_id"]
            assert detail["record"]["binding_digest"] == implementation["binding_digest"]
            (project.workspace / "answer.txt").write_bytes(b"changed")
            response = await client.call_tool("plan_status", args)
            assert not response.isError and not response.structuredContent["record_current"]
            assert response.structuredContent["record"]["verdict"] == "PASS"

    asyncio.run(check())


def test_governed_resume_tracks_pending_completed_and_stale_without_replay(project):
    link = governed(project)

    def check(status, reusable):
        enriched = pair(project)
        assert enriched["resume"]["evidence"]["bounded_status"] == status
        assert enriched["reuse"] == project.task_status("fix-answer", 1, view="compact")["reuse"]
        assert enriched["reuse"]["reusable"] is reusable
        return enriched["reuse"]

    assert check("pending_approval", False)["run_ids"] == []
    project.approve_task("fix-answer", 1, link["proposal_digest"])
    report = project.execute_task("fix-answer", 1)
    assert check("completed", True)["run_ids"] == report["completion"]["run_ids"][1:]
    (project.workspace / "dependency.txt").write_bytes(b"changed externally")
    stale = check("stale", False)
    assert "task_inputs_changed" in stale["invalidations"] and stale["run_ids"] == []
    assert (project.workspace / "executions.txt").read_bytes() == b"x"


def test_enriched_resume_matches_cli_and_real_mcp_stdio_without_an_extra_tool(project):
    pytest.importorskip("mcp")
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    link = governed(project)
    project.approve_task("fix-answer", 1, link["proposal_digest"])
    project.execute_task("fix-answer", 1)
    common = ["-m", "aag", "--workspace", str(project.workspace),
              "--runtime-dir", str(project.paths.state.parent)]
    env = {"PYTHONPATH": os.pathsep.join(sys.path), "PYTHONDONTWRITEBYTECODE": "1"}
    cwd = str(project.workspace.parent)
    output = subprocess.check_output(
        [sys.executable, *common, "plan", "status", "answer", "--view", "resume_with_reuse"],
        cwd=cwd, env={**os.environ, **env}, timeout=60,
    )
    expected = json.loads(output)
    assert expected == pair(project) and expected["reuse"]["reusable"]
    params = StdioServerParameters(command=sys.executable, args=[*common, "mcp"], cwd=cwd, env=env)

    async def check():
        async with stdio_client(params, errlog=sys.stderr) as streams, ClientSession(*streams) as client:
            await client.initialize()
            schemas = {tool.name: tool.inputSchema for tool in (await client.list_tools()).tools}
            assert set(schemas) == set(tool_names())
            assert "resume_with_reuse" not in schemas
            assert schemas["plan_status"]["properties"]["view"]["enum"] == list(PLAN_STATUS_VIEWS)
            for view, result in (("resume", expected["resume"]), ("resume_with_reuse", expected)):
                response = await client.call_tool("plan_status", {"plan_id": "answer", "view": view})
                assert not response.isError and response.structuredContent == result

    asyncio.run(check())
    assert (project.workspace / "executions.txt").read_bytes() == b"x"
