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
            assert all(e["cancel_origin"] == "caller" for e in events)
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


@pytest.mark.parametrize("concurrent", [False, True])
@pytest.mark.parametrize(("outcome", "sdk_code"), [
    ("success", None), ("method_rejected", -32601), ("mcp_error", -32603),
    ("transport_error", None), ("transport_error", -32000), ("cancelled", None),
    ("cancelled", 0), ("incomplete", None), ("error", None),
])
def test_grace_reports_the_actual_completion_without_retry(concurrent, outcome, sdk_code):
    pytest.importorskip("mcp")
    from mcp.shared.exceptions import McpError
    from mcp.types import ErrorData

    from benchmarks.startup import LISTS, discover

    async def run():
        calls, events = [], []
        wait = asyncio.wait

        async def expire(tasks, *, timeout):
            # Force the deadline before delivery, independently of scheduling and wall time.
            if timeout == 0:
                return set(), set(tasks)
            await asyncio.sleep(0)
            return await wait(tasks, timeout=0 if outcome == "incomplete" else timeout)

        def operation(method):
            async def respond():
                calls.append(method)
                if outcome == "incomplete":
                    await asyncio.Event().wait()
                if sdk_code is not None:
                    message = "Request cancelled" if sdk_code == 0 else "private request"
                    raise McpError(ErrorData(code=sdk_code, message=message))
                if outcome == "cancelled":
                    raise asyncio.CancelledError
                if outcome == "transport_error":
                    raise ConnectionError("private endpoint")
                if outcome == "error":
                    raise ValueError("private failure")
                return "private result"
            return respond

        client = SimpleNamespace(**{method: operation(method) for method in LISTS})
        caps = SimpleNamespace(tools=True, resources=True, prompts=True)
        with patch.object(asyncio, "wait", expire):
            assert await discover(client, caps, concurrent, events, timeout=0, grace=5) is None
        assert sorted(calls) == sorted(LISTS) and len(events) == 4
        assert [e["request"] for e in events] == [1, 2, 3, 4]
        assert all(e["status"] == "timeout" and e["timeout_ns"] <= e["duration_ns"] for e in events)
        assert all(e["grace_outcome"] == outcome and e["late"] == (outcome == "success") for e in events)
        assert "private" not in json.dumps(events)

    asyncio.run(run())


def test_grace_cleanup_does_not_wait_for_uncooperative_delivery():
    pytest.importorskip("mcp")
    from benchmarks.startup import discover

    async def run():
        stopped, release = asyncio.Event(), asyncio.Event()

        async def stalled():
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                stopped.set()
                await release.wait()
                raise ConnectionError("private")

        events = []
        try:
            async with asyncio.timeout(2):
                await discover(SimpleNamespace(list_tools=stalled), SimpleNamespace(tools=True),
                               False, events, timeout=0)
                await stopped.wait()
            assert events[0]["grace_outcome"] == "incomplete"
        finally:
            release.set()
            await asyncio.sleep(0)

    asyncio.run(run())


@pytest.mark.parametrize("concurrent", [False, True])
def test_cancelling_grace_keeps_the_original_timeout(concurrent):
    pytest.importorskip("mcp")
    from benchmarks.startup import discover

    async def run():
        events = []
        entered = asyncio.Event()
        wait = asyncio.wait

        async def watching(tasks, *, timeout):
            if timeout:
                entered.set()
            return await wait(tasks, timeout=timeout)

        with patch.object(asyncio, "wait", watching):
            operation = asyncio.create_task(discover(
                SimpleNamespace(list_tools=asyncio.Event().wait), SimpleNamespace(tools=True),
                concurrent, events, timeout=0, grace=30))
            await asyncio.wait_for(entered.wait(), 2)
            operation.cancel()
            with pytest.raises(asyncio.CancelledError):
                await operation
        assert events[0]["status"] == "timeout" and not events[0]["late"]
        assert events[0]["grace_outcome"] == "interrupted"
        assert events[0]["cancel_origin"] == "caller"

    asyncio.run(run())


def test_session_deadline_is_distinct_from_a_method_timeout():
    pytest.importorskip("mcp")
    from benchmarks import startup

    async def stalled(params, paths, concurrent, row, timeout):
        await startup.discover(SimpleNamespace(list_tools=asyncio.Event().wait),
                               SimpleNamespace(tools=True), False, row["requests"], timeout=60)

    async def expired(params, paths, concurrent, row, timeout):
        row["timeout_scope"] = "discovery"
        raise TimeoutError

    async def run():
        for operation, scope in ((stalled, "session"), (expired, "discovery")):
            row = {"requests": [], "status": "success"}
            with patch.object(startup, "session", operation):
                await startup._timed_session(None, [], False, row, 0 if operation is stalled else 60)
            assert row["status"] == "timeout" and row["timeout_scope"] == scope
            if scope == "session":
                event, = row["requests"]
                assert event["status"] == "cancelled" and event["cancel_origin"] == "session_deadline"

    asyncio.run(run())
