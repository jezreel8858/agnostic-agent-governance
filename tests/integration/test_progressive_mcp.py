"""Real MCP sessions, deterministic choices. These tests do not run a host or model."""

import asyncio
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from test_mcp_windows import profiles as profiles
from test_mcp_windows import setup
from test_workspace_discovery import inventory

pytest.importorskip("mcp")

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import aag
from aag.application.service import parallel_runtime
from benchmarks.mcp_agents import CORPUS, digest
from benchmarks.progressive import journey
from benchmarks.progressive_client import Discovery, demands, pending, project_inputs


@asynccontextmanager
async def connection(args, groups, window, mode="progressive"):
    params = StdioServerParameters(command=sys.executable, args=["-B", "-m", *args],
                                   env={"PYTHONPATH": str(Path(aag.__file__).resolve().parents[1])})
    client = Discovery(mode)
    async with (stdio_client(params) as (reader, writer),
                ClientSession(reader, writer, message_handler=client.notification) as session):
        hello = await session.initialize()
        await client.load(session, hello, capabilities=groups, window=window)
        try:
            yield client, session
        finally:
            client.invalidate()


def test_disposable_ide_pilot_empty_list_advanced_read_full_fallback_and_profile_change():
    async def scenario():
        groups = [*CORPUS["profile"], "collaboration"]
        window = CORPUS["window"]
        args = ["benchmarks.mcp_agents", "--serve-discovery"]
        async with connection(args, groups, window) as (client, sdk):
            index = client.initial
            assert "demands" in index["work_context"] and "pending" in index["pending"]
            assert "projects" in index["workspace_inventory"] and "plans" in index["plan_list"]
            assert all(isinstance(v, str) for v in index.values())
            for name in index:
                with pytest.raises(KeyError):
                    client.exposed(name)
            assert await journey(client, window, True, "repo-01") == "empty_list"
            assert [c["tool"] for c in client.calls] == [
                "work_context", "workspace_inventory", "pending", "plan_list", "work_context",
            ]
            assert client.calls[0]["input"] == digest({"request": {"schema_version": "1", "action": "list"}})
            advanced = client.exposed("plan_list")
            assert client.counts["hits"] == 1 and client.counts["loads"] == 4
            # Independent check after the measured actions, never an input to selection.
            listed = [t.model_dump(mode="json", by_alias=True, exclude_none=True)
                      for t in (await sdk.list_tools()).tools]
            assert advanced.definition() == next(t for t in listed if t["name"] == "plan_list")
            client.full()
            assert client.initial == listed
            assert await journey(client, window, True, "repo-01") == "empty_list"
            assert client.counts["loads"] == 4
            assert client.calls[0]["output"] == client.calls[-1]["output"]
            with pytest.raises(KeyError):
                client.select("unknown_tool")

        with pytest.raises(ValueError):
            await client.call(advanced, {})
        async with connection(["benchmarks.mcp_agents", "--serve"], CORPUS["profile"],
                              window, "full") as (other, sdk):
            assert not other.available("plan_list")
            with pytest.raises(ValueError):
                await other.call(advanced, {})
            with pytest.raises(KeyError):
                other.select("plan_list")
            for name in ("plan_list", "unknown_tool"):
                rejected = await sdk.call_tool(name, {})
                assert rejected.isError and rejected.structuredContent["error"]["code"] == "unknown_tool"
            assert await journey(other, window, True, "repo-01") == "empty_list"
            assert other.counts["loads"] == 0

    asyncio.run(scenario())


def test_simultaneous_windows_real_status_invalid_inputs_and_conflict(profiles):
    a, b, config = profiles
    selected = setup(profiles, "left")
    setup(profiles, "right")
    runtime = parallel_runtime("left", workspace=a, config_file=config)
    runtime.request({"schema_version": "1", "action": "create", "request_id": "fixture", "window": "left"})
    args = ["aag", "--workspace", str(a), "--config", str(config), "mcp"]
    groups = ["operations", "collaboration", "parallel"]

    async def scenario():
        async with (
            connection(args, groups, None) as (left, _),
            connection([*args, "--window", "right"], groups, "right") as (right, _),
        ):
            page, detail = await demands(left, "left")
            item, = page["items"]
            assert detail["work_id"] == item["work_id"]
            assert [c["input"] for c in left.calls] == [
                digest({"request": {"window": "left", "schema_version": "1", "action": "list"}}),
                digest({"request": {"window": "left", "schema_version": "1", "action": "status",
                                    "work_id": item["work_id"]}}),
            ]
            tool = right.select("work_context")
            for bad, code in (
                ({"action": "list"}, "unsupported_schema_version"),
                ({"schema_version": "1", "action": "status"}, "invalid_contract"),
                ({"schema_version": "1", "action": "list", "window": "left"}, "window_mismatch"),
            ):
                result = await right.call(tool, {"request": bad})
                assert result.isError and result.structuredContent["error"]["code"] == code
            await demands(right, "right")
            inv = await left.call(left.select("workspace_inventory"), {"window": "left", "observe": "auto"})
            row, = [r for r in inv.structuredContent["projects"] if r["alias"] == "A"]
            with pytest.raises(ValueError):
                await right.call(left.select("pending"), {})
            wrong = await pending(right, row, bound=True)
            assert wrong.isError and wrong.structuredContent["error"]["code"] == "window_mismatch"
            assert right.counts["recoveries"] == 0

            inventory(selected, a)
            runtime.windows.refresh()
            assert not (await pending(left, row, bound=False)).isError
            assert [c["tool"] for c in left.calls[-3:]] == ["pending", "workspace_inventory", "pending"]
            assert left.calls[-3]["error"] == "inventory_conflict" and left.counts["recoveries"] == 1
            left.invalidate()
            assert right.select("work_context") is tool

    asyncio.run(scenario())


def test_cross_project_context_and_missing_context_are_rejected_after_fallback(profiles):
    from aag.application.service import Ecosystem

    _, _, config = profiles
    setup(profiles, "team", ecosystem=Ecosystem("demo", config_file=config))
    args = ["aag", "--ecosystem", "demo", "--config", str(config), "mcp", "--window", "team"]

    async def scenario():
        groups = ["operations", "collaboration", "parallel", "ecosystem"]
        async with connection(args, groups, "team") as (client, _):
            inv = await client.call(client.select("workspace_inventory"), {"observe": "auto"})
            first, second = inv.structuredContent["projects"]
            client.full()
            plans = client.select("plan_list")
            good = project_inputs(plans, first)
            for inputs, code in (
                ({"project_ref": first["project_ref"]}, "work_context_required"),
                ({**good, "work_context": second["context"]}, "handoff_project_mismatch"),
            ):
                bad = await client.call(plans, inputs)
                assert bad.isError and bad.structuredContent["error"]["code"] == code
            assert not (await client.call(plans, good)).isError
            assert len(client.calls) == 4

    asyncio.run(scenario())
