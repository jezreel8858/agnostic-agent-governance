"""Discovery timing and scope tests using only disposable SDK sessions."""

import asyncio
import json
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from test_mcp_windows import connect_window, setup
from test_mcp_windows import profiles as profiles

from aag.interfaces import mcp


def test_minimal_cli_skips_projection_and_provider_imports(tmp_path):
    # Fresh isolated client. Simulate a missing optional extra even on MCP runners.
    code = """
import sys
from pathlib import Path
sys.modules['mcp'] = None
from aag.interfaces import cli, mcp
from aag.domain.errors import GovernanceError
assert not {
    'aag.adapters.hosts.projections', 'aag.adapters.hosts.inventory',
    'aag.adapters.knowledge.notebooklm', 'aag.application.ecosystem_plans',
}.intersection(sys.modules)
try:
    mcp.create_server(workspace=Path.cwd())
except GovernanceError as error:
    assert error.code == 'optional_dependency_missing'
else:
    raise AssertionError('MCP must remain optional')
"""
    subprocess.run([sys.executable, "-I", "-B", "-c", code], cwd=tmp_path, check=True, timeout=60)
    assert not list(tmp_path.iterdir())


def test_concurrent_catalogs_are_detached_and_project_once(profiles):
    anchor, _, config = profiles
    setup(profiles, "scope")
    bound = mcp.create_server(anchor, config_file=config, window="scope")
    plain = mcp.create_server(anchor, config_file=config)

    async def read():
        from mcp.server.fastmcp import FastMCP

        with patch.object(mcp, "project_input", wraps=mcp.project_input) as project:
            with patch.object(FastMCP, "run_stdio_async") as serve:
                await bound.run_stdio_async()
                serve.assert_awaited_once()
                assert project.call_count > 0
            left, right = await asyncio.gather(bound.list_tools(), bound.list_tools())
            assert left == right and project.call_count == len(left)
            for tool in left:
                tool.description = "private"
                tool.inputSchema["properties"].clear()
                if tool.outputSchema:
                    tool.outputSchema.clear()
            left.clear()
            assert right == await bound.list_tools()
            other = await plain.list_tools()
            assert project.call_count == len(right) + len(other)
            assert other != right and all(t.description != "private" for t in other)
            assert right == await bound.list_tools()

    asyncio.run(read())


def test_cancel_discovery_then_restart_real_stdio(profiles):
    from benchmarks.startup import LISTS, discover

    anchor, _, config = profiles
    setup(profiles, "one", multi=False)
    setup(profiles, "two")
    capabilities = SimpleNamespace(tools=True, resources=True, prompts=True)

    async def run():
        async with connect_window(config, anchor, "one") as client:
            events = []
            entered = asyncio.Event()
            received = set()

            def hold(method):
                async def stalled():
                    reply = await getattr(client, method)()
                    received.add(method)
                    if received == LISTS.keys():
                        entered.set()
                    await asyncio.Event().wait()
                    return reply
                return stalled

            # Cancel delivery only after the SDK received all four real replies.
            # Otherwise closing stdio races the SDK's remaining response writers.
            proxy = SimpleNamespace(**{method: hold(method) for method in LISTS})
            request = asyncio.create_task(discover(proxy, capabilities, True, events, timeout=90))
            try:
                await asyncio.wait_for(entered.wait(), timeout=30)
            finally:
                request.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await request
            assert all(e["status"] == "cancelled" for e in events)
            assert len({e["request"] for e in events}) == 4

        async with connect_window(config, anchor, "two") as client:
            events = []
            assert await discover(client, capabilities, True, events, timeout=30)
            assert [e["status"] for e in events] == ["success"] * 4
            result = await client.call_tool("workspace_inventory", {"observe": "auto"})
            assert result.structuredContent["window"] == "two"
            assert len(result.structuredContent["projects"]) == 2
            assert not result.structuredContent["observation"]["cached"]

    asyncio.run(run())


def test_discovery_deadline_late_and_unsupported_are_distinct():
    pytest.importorskip("mcp")
    from mcp.shared.exceptions import McpError
    from mcp.types import ErrorData

    from benchmarks.startup import discover

    async def rejected():
        raise McpError(ErrorData(code=-32601, message="private request"))

    async def run():
        release = asyncio.Event()
        wait = asyncio.wait

        async def delayed():
            await release.wait()
            return "private response"

        async def expire(tasks, *, timeout):
            done, pending = await wait(tasks, timeout=timeout)
            release.set()
            return done, pending

        caps = SimpleNamespace(tools=True)
        events = []
        client = SimpleNamespace(list_tools=delayed)
        with patch.object(asyncio, "wait", expire):
            await discover(client, caps, False, events, timeout=0, grace=5)
        assert events[0]["status"] == "timeout" and events[0]["late"]
        assert all(e["status"] == "unsupported" for e in events[1:])
        assert "private" not in json.dumps(events)
        client.list_tools = rejected
        events = []
        await discover(client, caps, True, events, timeout=10)
        assert events[0]["status"] == "method_rejected"
        assert "private" not in json.dumps(events)
        events = []
        client.list_tools = asyncio.Event().wait
        await discover(client, caps, True, events, timeout=0)
        assert events[0]["status"] == "timeout" and not events[0]["late"]

    asyncio.run(run())
