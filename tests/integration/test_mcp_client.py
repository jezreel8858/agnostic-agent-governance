"""First contact and bounded recovery over the official SDK's stdio transport."""

import asyncio

import pytest
from test_mcp_windows import connect_window, setup
from test_mcp_windows import profiles as profiles
from test_parallel_scenario import binding, create, participant, server
from test_parallel_scenario import request as work_request
from test_parallel_scenario import setup as setup_parallel
from test_service import request as operation
from test_workspace_discovery import inventory

from aag.application.service import parallel_runtime


def work_call(catalog, intent, item=None):
    """Discover the tool, discriminator and required values solely from tools/list."""
    matches = []
    for tool in catalog:
        request = tool.inputSchema.get("properties", {}).get("request", {})
        for case in request.get("oneOf", []):
            if case.get("properties", {}).get("action", {}).get("const") == intent:
                matches.append((tool, request, case))
    (tool, request, case), = matches
    assert intent in tool.description and intent in request["properties"]["action"]["enum"]
    fields = {**request["properties"], **case["properties"]}
    payload = {}
    for key in [*request["required"], *case["required"]]:
        payload[key] = fields[key]["const"] if "const" in fields[key] else item[key]
    return tool.name, {"request": payload}


@pytest.mark.parametrize("existing", [False, True])
def test_catalog_only_first_list_then_status(profiles, existing):
    anchor, _, config = profiles
    setup(profiles, "first")
    runtime = parallel_runtime("first", workspace=anchor, config_file=config)
    fixture = {"schema_version": "1", "window": "first"}
    if existing:
        runtime.request({**fixture, "action": "create", "request_id": "fixture"})
    before = runtime.request({**fixture, "action": "list"})

    async def scenario():
        async with connect_window(config, anchor, "first") as client:
            catalog = (await client.list_tools()).tools
            first = work_call(catalog, "list")
            page = await client.call_tool(*first)
            assert not page.isError and page.structuredContent == before
            assert first == ("work_context", {"request": {"schema_version": "1", "action": "list"}})
            if page.structuredContent["items"]:
                item, = page.structuredContent["items"]
                second = work_call(catalog, "status", item)
                status = await client.call_tool(*second)
                assert not status.isError and status.structuredContent["work_id"] == item["work_id"]
                assert second[1]["request"]["work_id"] == item["work_id"]
            else:
                assert not existing and not page.structuredContent["has_more"]

    asyncio.run(scenario())
    assert runtime.request({**fixture, "action": "list"}) == before


async def read_pending(call, original):
    """Consumer policy for a single intent. Never rebuild server context identifiers."""
    previous = original["context"]
    result = await call("pending", work_context=previous)
    if not result.isError:
        return result
    error = result.structuredContent["error"]
    assert error["code"] == "inventory_conflict" and not error["operator_action_required"]
    assert "workspace_inventory" in error["remediation"] and "once" in error["remediation"]
    observed = await call("workspace_inventory", observe="auto")
    if observed.isError or observed.structuredContent["window"] != previous["window"]:
        return None
    candidates = [
        row["context"] for row in observed.structuredContent["projects"]
        if row["project_id"] == original["project_id"]
        and row["project_ref"] == row["context"]["project_ref"] == previous["project_ref"]
        and row["context"]["window"] == previous["window"]
        and row["context"]["inventory_generation"] == observed.structuredContent["generation"]
        and row["context"]["inventory_generation"] > previous["inventory_generation"]
    ]
    if len(candidates) == 1:
        return await call("pending", work_context=candidates[0])
    return None


@pytest.mark.parametrize("case", ["same", "removed", "ambiguous", "conflict_again"])
def test_inventory_conflict_recovery_is_one_read_for_the_exact_target(profiles, case):
    anchor, _, config = profiles
    selected = setup(profiles, "live")
    windows = parallel_runtime("live", workspace=anchor, config_file=config).windows

    async def scenario():
        async with connect_window(config, anchor, "live") as client:
            initial = await client.call_tool("workspace_inventory", {"observe": "auto"})
            alias = "B" if case == "removed" else "A"
            original, = [row for row in initial.structuredContent["projects"] if row["alias"] == alias]
            # External fixture change: retire B before the client uses its cached inventory.
            inventory(selected, anchor)
            current = windows.refresh()
            calls = []

            async def call(name, **inputs):
                calls.append((name, inputs))
                result = await client.call_tool(name, inputs)
                if name == "workspace_inventory":
                    assert not result.isError and result.structuredContent["projects"] == current["projects"]
                    if case == "ambiguous":
                        # A duplicate injected at the client boundary, never published by AAG.
                        rows = result.structuredContent["projects"]
                        rows.append(rows[0])
                    elif case == "conflict_again":
                        # The operator switches inventory files without changing the project.
                        alternate = inventory(config.parent / "alternate.json", anchor)
                        windows.sync(source="inventory", inventory=alternate)
                return result

            result = await read_pending(call, original)
            expected = [("pending", {"work_context": original["context"]}),
                        ("workspace_inventory", {"observe": "auto"})]
            if case in {"removed", "ambiguous"}:
                assert result is None
            else:
                expected.append(("pending", {"work_context": current["projects"][0]["context"]}))
                if case == "conflict_again":
                    assert result.isError and result.structuredContent["error"]["code"] == "inventory_conflict"
                else:
                    assert not result.isError and result.structuredContent["items"] == []
            assert calls == expected
            assert list(windows.selected()["projects"]) == [current["projects"][0]["project_ref"]]

    asyncio.run(scenario())


def same_work(previous, status):
    matches = []
    for target in status["targets"]:
        context = target.get("context")
        if (context and context["inventory_generation"] > previous["inventory_generation"]
                and context == {**previous, "inventory_generation": context["inventory_generation"]}):
            matches.append(context)
    return matches[0] if len(matches) == 1 else None


def test_work_context_recovery_reads_same_work_and_session_in_ecosystem(tmp_path):
    pytest.importorskip("mcp")
    runtime, refs, config = setup_parallel(tmp_path)
    tree, = create(runtime, "existing", refs["A"])
    session = runtime.request(participant(tree, "reviewer", "review"))["session_ref"]

    async def scenario():
        async with server(config) as call:
            request = {"schema_version": "1", "window": "idea", "action": "status",
                       "work_id": tree["work_id"], "session_ref": session}
            original = (await call("work_context", request=request))["targets"][0]["context"]
            alternate = inventory(config.parent / "alternate.json", config.parent / "A")
            runtime.windows.sync(source="inventory", inventory=alternate)
            target = {"project_ref": original["project_ref"]}
            failed = await call("pending", "inventory_conflict", work_context=original, **target)
            hint = failed["error"]["remediation"]
            assert all(key in hint for key in ("status", "work_id", "session_ref", "worktree_ref"))
            recovered = same_work(original, await call("work_context", request=request))
            assert recovered["inventory_generation"] > original["inventory_generation"]
            result = await call("pending", work_context=recovered, **target)
            assert result["project_ref"] == target["project_ref"] and result["result"]["items"] == []

            changed = {**recovered, "revision": recovered["revision"] + 1}
            failure = await call("pending", "worktree_changed", work_context=changed, **target)
            assert failure["error"]["operator_action_required"] and not failure["error"]["retryable"]

            # A different session takes the lease. The consumer refuses the new generation.
            writer = runtime.request(participant(tree, "writer"))["session_ref"]
            runtime.request(work_request("claim", **binding(tree), session_ref=writer, generation=0))
            changed = await call("work_context", request=request)
            assert changed["targets"][0]["context"]["generation"] != recovered["generation"]
            assert same_work(original, changed) is None
            denied = await call("prepare", "reservation_stale", work_context=recovered,
                                request=operation("read"), **target)
            assert denied["error"]["operator_action_required"] and not denied["error"]["retryable"]

    asyncio.run(scenario())
