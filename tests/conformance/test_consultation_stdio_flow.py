"""Real AAG CLI/MCP lifecycle with a local upstream MCP fixture, never a live account."""

import asyncio
import json
import os
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

from aag.application.project import initialize
from aag.contracts.validation import validate


def test_official_stdio_consultation_requires_exact_cli_approval_and_keeps_citations_advisory(tmp_path):
    pytest.importorskip("mcp")
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    integration = Path(__file__).parents[1] / "integration"
    make_fixture = runpy.run_path(str(integration / "knowledge_fixture.py"))["make_sync_fixture"]
    sync = make_fixture(tmp_path)
    project = sync["config"]["projects"]["orders"]
    active = sync["states"][project["state_key"]]["active"]
    active[sync["key"]]["sourceId"] = "source-a"
    sync["save"]()

    workspace = tmp_path / "consumer-workspace"
    workspace.mkdir()
    initialize(workspace, "stdio-consultation-fixture")
    runtime = tmp_path / "runtime"
    provider_log = tmp_path / "provider-calls.jsonl"
    config = tmp_path / "operator.toml"
    provider_script = integration / "fixtures" / "notebooklm_server.py"
    quote = json.dumps
    settings = [
        "[knowledge.connections.notes]", 'destination_id = "restricted"',
        "[knowledge.connections.notes.provider]", 'adapter = "notebooklm-mcp"',
        'transport = "stdio"', 'contract_version = "0.16.9"', 'package_version = "0.16.9"',
        f"command = {quote(sys.executable)}", f"args = [{quote(str(provider_script))}]",
        "poll_interval_seconds = 0.1",
        f'env = {{ AAG_NOTEBOOK_LOG = {quote(str(provider_log))}, AAG_NOTEBOOK_FIXTURE = "success" }}',
        "[knowledge.connections.notes.catalog]", 'adapter = "notebooklm-codebase-sync"',
        *[f"{name} = {quote(value)}" for name, value in sync["config"].items()
          if name != "projects"],
    ]
    for alias, source in sync["config"]["projects"].items():
        settings.append(f"[knowledge.connections.notes.catalog.projects.{quote(alias)}]")
        settings.extend(f"{name} = {quote(value)}" for name, value in source.items())
    config.write_text("\n".join(settings) + "\n", encoding="utf-8")
    assert not config.is_relative_to(workspace)

    query = {
        "schema_version": "1", "request_id": "stdio-query", "task_id": "inspect-orders",
        "connection_id": "notes", "project_ids": ["orders"],
        "target_revisions": {"orders": sync["targets"]["orders"]},
        "question": "Which published source supports the orders contract?",
        "budget": {"timeout_seconds": 30, "max_output_bytes": 8192, "max_calls": 3},
    }
    arguments = ["-m", "aag", "--workspace", str(workspace),
                 "--runtime-dir", str(runtime), "--config", str(config)]
    source_directory = str(Path(__file__).parents[2] / "src")
    # The official stdio client forwards a restricted environment. Select this
    # worktree explicitly instead of an unrelated editable installation.
    parameters = StdioServerParameters(
        command=sys.executable, args=[*arguments, "mcp"],
        env={"PYTHONPATH": source_directory},
    )

    async def approve(run_id, digest):
        return await asyncio.to_thread(
            subprocess.run,
            [sys.executable, *arguments, "approve", run_id, "--digest", digest],
            capture_output=True, text=True, encoding="utf-8", timeout=15,
            env={**os.environ, "PYTHONPATH": source_directory},
        )

    async def scenario():
        async with stdio_client(parameters, errlog=sys.stderr) as (read, write):
            async with ClientSession(read, write) as client:
                await client.initialize()
                tools = {tool.name for tool in (await client.list_tools()).tools}
                assert "consultation_prepare" in tools and "consultation_execute" in tools
                assert not {"approve", "resolve", "consultation_approve"} & tools

                prepared = await client.call_tool("consultation_prepare", {"request": query})
                assert not prepared.isError
                report = prepared.structuredContent
                validate("consultation_report", report)
                assert report["status"] == "pending_approval"
                run = report["run"]
                assert run["authorization"] is None
                assert run["request"]["remote"] == {
                    "connection_id": "notes", "destination_id": "restricted",
                    "collection_ref": sync["config"]["notebook_id"],
                    "source_ids": ["source-a"],
                }
                repeated = await client.call_tool("consultation_prepare", {"request": query})
                assert repeated.structuredContent["run"]["run_id"] == run["run_id"]
                denied = await client.call_tool("consultation_execute", {"run_id": run["run_id"]})
                assert denied.isError
                wrong = await approve(run["run_id"], "0" * 64)
                assert wrong.returncode == 2
                assert json.loads(wrong.stderr)["error"]["code"] == "approval_digest_mismatch"
                assert not provider_log.exists()

                approval = await approve(run["run_id"], run["request_digest"])
                assert approval.returncode == 0, approval.stderr
                authorized = json.loads(approval.stdout)
                assert authorized["status"] == "ready"
                assert authorized["authorization"]["source"] == "local_operator"
                assert authorized["authorization"]["request_digest"] == run["request_digest"]
                assert not provider_log.exists()

                executed = await client.call_tool("consultation_execute", {"run_id": run["run_id"]})
                assert not executed.isError
                result = executed.structuredContent
                validate("consultation_report", result)
                assert result["status"] == "succeeded"
                consultation = result["consultation"]
                assert consultation["authority"] == "consultative_only"
                assert consultation["provenance"]["source_ids"] == ["source-a"]
                assert consultation["provider"]["live_qualified"] is False
                analysis = consultation["analysis"]
                assert analysis["answer"] == "Consultative answer [1]."
                assert analysis["continuation_ref"] == "fixture-conversation"
                assert analysis["metrics"]["cost"] is None
                citation = analysis["citations"][0]
                assert citation["source_id"] == "source-a"
                assert citation["provenance"]["commit"] == sync["targets"]["orders"]
                assert citation["verification"]["source_allowed"] is True
                # This upstream contract supplies a source ID and quotation,
                # not original file coordinates. Success must not invent them.
                assert citation["verification"]["status"] == "unconfirmed"
                assert "citation_span_missing" in citation["verification"]["reasons"]
                assert citation["verification"]["semantic_support"] == "not_evaluated"
                assert not {"path", "start_line", "end_line"} & citation.keys()
                verification = result["run"]["result"]["verification"]
                assert verification["kind"] == "knowledge_consultation"
                assert not {"checks", "exit_code"} & verification.keys()
                assert result["run"]["authorization"] == authorized["authorization"]

                status = await client.call_tool("consultation_status", {"run_id": run["run_id"]})
                assert not status.isError
                events = status.structuredContent["run"]["events"]
                checkpoints = [event for event in events if event["kind"] == "checkpoint"]
                assert checkpoints[0]["payload"]["phase"] == "reserved"
                assert checkpoints[0]["payload"]["call_count"] == 1
                assert checkpoints[-1]["payload"]["call_count"] == 2
                assert events[-1]["kind"] == "succeeded"
                replay = await client.call_tool("consultation_execute", {"run_id": run["run_id"]})
                assert not replay.isError and replay.structuredContent["status"] == "succeeded"

        calls = [json.loads(line) for line in provider_log.read_text(encoding="utf-8").splitlines()]
        assert [call["name"] for call in calls] == ["notebook_query_start", "notebook_query_status"]
        submitted = calls[0]["arguments"]
        assert submitted["notebook_id"] == sync["config"]["notebook_id"]
        assert submitted["source_ids"] == ["source-a"] and submitted["query"] == query["question"]
        assert submitted["new_conversation"] is True and submitted["conversation_id"] is None
        assert submitted["disable_headless"] == "1" and submitted["retries"] == "0"

    asyncio.run(asyncio.wait_for(scenario(), timeout=45))
