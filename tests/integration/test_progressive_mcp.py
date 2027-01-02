"""Real MCP sessions, deterministic choices. These tests do not run a host or model."""

import asyncio
import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryFile

import pytest
from test_mcp_windows import profiles as profiles
from test_mcp_windows import setup
from test_workspace_discovery import inventory

pytest.importorskip("mcp")

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import aag
from aag.application.service import parallel_runtime
from benchmarks.context_matrix import PROFILES
from benchmarks.mcp_agents import CORPUS, digest
from benchmarks.progressive import METRICS, MODES, TARGET, journey
from benchmarks.progressive_client import Discovery, demands, pending, project_inputs
from scripts.discovery_check import Host, prepare, snapshot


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
            plan_tool = advanced.definition()
            cursor = plan_tool["inputSchema"]["properties"]["after"]
            assert {"type": "string", "minLength": 1} in cursor["anyOf"]
            assert "Omit after" in plan_tool["description"]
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


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("ecosystem", [False, True], ids=["individual", "ecosystem"])
@pytest.mark.parametrize("bound", [False, True], ids=["unbound", "bound"])
def test_journey_keeps_recovered_project_for_plan_list(
    tmp_path, monkeypatch, mode, ecosystem, bound,
):
    root = tmp_path.resolve() / "fixture"
    groups = PROFILES["full"] + (["ecosystem"] if ecosystem else [])
    paths, options, generation = prepare(root, 2, capabilities=groups, ecosystem=ecosystem)
    window = options["window"]
    runtime = parallel_runtime(**options)
    demand = runtime.request({"schema_version": "1", "window": window,
                              "action": "create", "request_id": "fixture"})
    alternate = inventory(root / "operator.json", *paths)
    server = StdioServerParameters(
        command=sys.executable,
        args=["-B", "-c", "from benchmarks.progressive import serve; serve()", str(root),
              "ecosystem" if ecosystem else "individual", window if bound else ""],
        env={"PYTHONPATH": str(Path(aag.__file__).resolve().parents[1])},
    )
    host = Host(paths)
    client = Discovery(mode)
    call = client.call
    contracts, selections, requests = {}, [], []

    async def observe(contract, arguments):
        assert contracts.setdefault(contract.name, contract) is contract
        requests.append((contract.name, arguments))
        before = snapshot(root)
        result = await call(contract, arguments)
        assert snapshot(root) == before
        if contract.name == "workspace_inventory":
            data = result.structuredContent
            project, = [p for p in data["projects"] if p["alias"] == TARGET]
            assert project["context"]["inventory_generation"] == data["generation"]
            selections.append(project)
            if len(selections) == 1:
                # The operator switches sources between reads, outside the measured server.
                assert data["generation"] == generation
                runtime.windows.sync(source="inventory", inventory=alternate)
        return result

    async def scenario(log):
        monkeypatch.setattr(client, "call", observe)
        async with (
            stdio_client(server, errlog=log) as (reader, writer),
            ClientSession(reader, writer, list_roots_callback=lambda _: host.list_roots(),
                          message_handler=client.notification) as session,
        ):
            hello = await session.initialize()
            await client.load(session, hello, capabilities=groups, window=window if bound else None)
            assert await journey(client, window, bound, TARGET) == "status"
            client.invalidate()

    with TemporaryFile() as log:
        asyncio.run(scenario(log))
        log.seek(0)
        counts, = [json.loads(line[len(METRICS):]) for line in log if line.startswith(METRICS)]
    assert counts["sql_writes"] == 0
    original, current = selections
    assert original["context"]["inventory_generation"] == generation
    assert current["project_id"] == original["project_id"]
    assert current["project_ref"] == original["project_ref"]
    advanced = current["context"]["inventory_generation"]
    assert advanced > generation
    assert current["context"] == {**original["context"], "inventory_generation": advanced}
    scope = {} if bound else {"window": window}
    route = {"project_ref": original["project_ref"]} if ecosystem else {}
    query = {"request": {"schema_version": "1", "action": "list", **scope}}
    status = {"request": {**query["request"], "action": "status", "work_id": demand["work_id"]}}
    read = {"observe": "auto", **scope}
    assert requests == [
        ("work_context", query), ("work_context", status),
        ("workspace_inventory", read), ("pending", {"work_context": original["context"], **route}),
        ("workspace_inventory", read), ("pending", {"work_context": current["context"], **route}),
        ("plan_list", {"work_context": current["context"], **route}), ("work_context", query),
    ]
    assert [c["error"] for c in client.calls] == [None] * 3 + ["inventory_conflict"] + [None] * 4
    assert client.counts["list_calls"] == client.counts["recoveries"] == 1
    assert client.counts["loads"] == (4 if mode == "progressive" else 0)
    assert client.counts["invalidations"] == 1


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
            wrong, project = await pending(right, row, bound=True)
            assert wrong.isError and wrong.structuredContent["error"]["code"] == "window_mismatch"
            assert project is None
            assert right.counts["recoveries"] == 0

            inventory(selected, a)
            runtime.windows.refresh()
            recovered, project = await pending(left, row, bound=False)
            assert not recovered.isError and project["project_id"] == row["project_id"]
            assert project["context"]["inventory_generation"] > row["context"]["inventory_generation"]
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
