"""Failure controls at the SDK boundary. No language model or remote account."""

import asyncio
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

pytest.importorskip("mcp")

from mcp import types

from benchmarks.progressive import compare, journey
from benchmarks.progressive_client import Discovery, choose_project, pending

HELLO = SimpleNamespace(protocolVersion="2025-11-25", instructions="Read only.")
GROUPS = ["parallel", "operations"]


def tool(name, description="Read a project. Further details."):
    return types.Tool(name=name, description=description, inputSchema={
        "type": "object", "properties": {"work_context": {}, "project_ref": {}},
    })


def page(*tools, cursor=None):
    return types.ListToolsResult(tools=list(tools), nextCursor=cursor)


def response(data, *, error=False):
    return types.CallToolResult(content=[], structuredContent=data, isError=error)


def test_paged_discovery_has_no_schema_side_channel_and_reconnect_drops_old_handles():
    async def exercise():
        first = tool("pending")
        sdk = AsyncMock()
        sdk.list_tools.side_effect = [
            page(first, cursor="next"), page(tool("workspace_inventory")),
            page(tool("pending")), page(tool("workspace_inventory")),
        ]
        client = Discovery("progressive")
        await client.load(sdk, HELLO, capabilities=GROUPS, window="one")
        assert sdk.list_tools.call_args.kwargs["params"].cursor == "next"
        assert client.initial == {"pending": "Read a project", "workspace_inventory": "Read a project"}
        with pytest.raises(KeyError):
            client.exposed("pending")
        old = client.select("pending")
        original = old.definition()
        assert original == first.model_dump(mode="json", by_alias=True, exclude_none=True)
        first.inputSchema.clear()
        old.definition()["inputSchema"].clear()
        assert client.select("pending") is old and old.definition() == original

        await client.notification(types.ServerNotification(root=types.ToolListChangedNotification(
            method="notifications/tools/list_changed"
        )))
        assert client.initial == [] and client.counts["invalidations"] == 1
        with pytest.raises(RuntimeError):
            client.full()
        await client.load(sdk, HELLO, capabilities=GROUPS, window="one")
        current = client.select("pending")
        with pytest.raises(ValueError):
            await client.call(old, {})
        await client.load(sdk, HELLO, capabilities=["parallel"], window="two")
        client.full()
        assert [t["name"] for t in client.initial] == ["workspace_inventory"]
        with pytest.raises(KeyError):
            client.select("pending")
        with pytest.raises(ValueError):
            await client.call(current, {})
        sdk.call_tool.assert_not_called()

    asyncio.run(exercise())


def test_notification_during_pagination_cannot_resurrect_a_partial_listing():
    async def exercise():
        client = Discovery("progressive")

        async def changed(*, params):
            if params is None:
                return page(tool("pending"), cursor="more")
            client.invalidate()
            return page(tool("workspace_inventory"))

        with pytest.raises(RuntimeError):
            await client.load(SimpleNamespace(list_tools=changed), HELLO, capabilities=GROUPS, window=None)
        assert not client.available("pending") and not client.available("workspace_inventory")

    asyncio.run(exercise())


@pytest.mark.parametrize("mode,description", [("full", "Read."), ("progressive", None)])
def test_full_without_search_or_with_unavailable_metadata(mode, description):
    async def exercise():
        sdk = AsyncMock()
        sdk.list_tools.return_value = page(tool("pending", description))
        client = Discovery(mode)
        await client.load(sdk, HELLO, capabilities=GROUPS, window=None)
        assert client.initial == [client.exposed("pending").definition()]
        assert not client.counts["index_bytes"]
        with pytest.raises(KeyError):
            client.select("plan_list")
        sdk.call_tool.assert_not_called()

    asyncio.run(exercise())


def test_assisted_selection_binds_the_displayed_option_and_fails_closed():
    def row(name):
        return dict(alias=name, project_id=name, project_ref=name,
                    context=dict(window="w", inventory_generation=1, project_ref=name))

    rows = [row(f"demo-{i}") for i in range(30)]
    inventory = dict(window="w", workspace_id="one", generation=1, projects=rows)
    only = dict(inventory, projects=rows[:1])
    assert choose_project(only)[1] == "sole"
    for answer in (True, -1, 31, "2", None, 0):
        with pytest.raises(ValueError, match="invalid_answer|cancelled"):
            choose_project(inventory, ask=lambda _: answer)
    selected, _ = choose_project(inventory, ask=lambda names: names.index("demo-19") + 1)
    rows.reverse()
    assert selected.current(inventory)["alias"] == "demo-19"
    for stale in (only, dict(inventory, workspace_id="two"), dict(inventory, projects=[])):
        with pytest.raises(ValueError, match="selection_lost"):
            selected.current(stale)
    with pytest.raises(ValueError, match="no_eligible_project"):
        choose_project(dict(inventory, projects=[]))
    with pytest.raises(ValueError, match="ambiguous_inventory"):
        choose_project(dict(inventory, projects=[row("One"), row("one")]))
    selected.current(inventory)["project_id"] = "replacement"
    with pytest.raises(ValueError, match="selection_lost"):
        selected.current(inventory)


def test_pending_without_conflict_keeps_the_original_selection():
    async def exercise():
        sdk = AsyncMock()
        sdk.list_tools.return_value = page(tool("pending"))
        sdk.call_tool.return_value = response({"items": []})
        client = Discovery("progressive")
        await client.load(sdk, HELLO, capabilities=GROUPS, window=None)
        row = {"project_id": "project", "project_ref": "ref",
               "context": {"window": "left", "project_ref": "ref", "inventory_generation": 2}}
        result, selected = await pending(client, row, bound=False)
        assert result is sdk.call_tool.return_value and selected is row
        sdk.call_tool.assert_awaited_once_with(
            "pending", {"work_context": row["context"], "project_ref": "ref"}
        )
        assert client.counts["recoveries"] == 0

    asyncio.run(exercise())


@pytest.mark.parametrize("change", [
    "same", "generation", "stale_context", "window", "ref", "project", "removed", "ambiguous",
    "suspended", "inventory_error", "again", "retry_error",
])
def test_bounded_inventory_retry_never_switches_scope(change):
    old = {"window": "left", "project_ref": "ref", "inventory_generation": 2}
    row = {"project_id": "project", "project_ref": "ref", "context": old}
    new = {**old, "inventory_generation": 3}
    current = {**row, "context": new}
    inventory = {"projects": [current], "window": "left", "generation": 3, "suspended": False}
    if change == "generation":
        inventory["generation"] = new["inventory_generation"] = 2
    elif change == "stale_context":
        new["inventory_generation"] = 2
    elif change == "ref":
        current["project_ref"] = new["project_ref"] = "different"
    elif change == "window":
        inventory["window"] = new["window"] = "right"
    elif change == "project":
        current["project_id"] = "other"
    elif change == "removed":
        inventory["projects"].clear()
    elif change == "ambiguous":
        inventory["projects"].append(current)
    elif change == "suspended":
        inventory["suspended"] = True
    conflict = response({"error": {"code": "inventory_conflict", "operator_action_required": False,
                                    "remediation": "Reread workspace_inventory once."}}, error=True)
    observed = (response({"error": {"code": "window_mismatch"}}, error=True)
                if change == "inventory_error" else response(inventory))
    retry = response({"items": []})
    if change == "again":
        retry = deepcopy(conflict)
    elif change == "retry_error":
        retry = response({"error": {"code": "work_context_required"}}, error=True)

    async def exercise():
        sdk = AsyncMock()
        sdk.list_tools.return_value = page(tool("pending"), tool("workspace_inventory"))
        sdk.call_tool.side_effect = [conflict, observed, retry]
        client = Discovery("progressive")
        await client.load(sdk, HELLO, capabilities=GROUPS, window=None)
        before = deepcopy(row)
        result, selected = await pending(client, row, bound=False)
        assert row == before
        calls = [c.args for c in sdk.call_tool.await_args_list]
        assert calls[:2] == [("pending", {"work_context": old, "project_ref": "ref"}),
                             ("workspace_inventory", {"observe": "auto", "window": "left"})]
        assert result.isError == (change != "same")
        if change == "same":
            assert selected is observed.structuredContent["projects"][0]
        else:
            assert selected is None
        if change in {"same", "again", "retry_error"}:
            assert result is retry
            assert calls[2:] == [("pending", {"work_context": new, "project_ref": "ref"})]
        else:
            assert result is (observed if observed.isError else conflict)
            assert len(calls) == 2

    asyncio.run(exercise())


def test_journey_stops_with_the_retry_diagnostic_before_plan_list(monkeypatch):
    def inventory(generation):
        context = {"window": "left", "project_ref": "ref", "inventory_generation": generation}
        row = {"alias": "A", "project_id": "project", "project_ref": "ref", "context": context}
        return response({"window": "left", "projects": [row], "generation": generation,
                         "suspended": False})

    async def exercise():
        monkeypatch.setattr("benchmarks.progressive.demands", AsyncMock(return_value=({}, None)))
        sdk = AsyncMock()
        sdk.list_tools.return_value = page(
            tool("workspace_inventory"), tool("pending"), tool("plan_list")
        )
        conflict = {"code": "inventory_conflict", "operator_action_required": False,
                    "remediation": "Reread workspace_inventory once."}
        failure = {"code": "window_mismatch", "operator_action_required": True}
        sdk.call_tool.side_effect = [
            inventory(2), response({"error": conflict}, error=True),
            inventory(3), response({"error": failure}, error=True),
        ]
        client = Discovery("progressive")
        await client.load(sdk, HELLO, capabilities=[*GROUPS, "collaboration"], window=None)
        with pytest.raises(RuntimeError) as diagnostic:
            await journey(client, "left", False, "A")
        assert diagnostic.value.args == (failure,)
        assert [c["tool"] for c in client.calls] == ["workspace_inventory", "pending"] * 2
        assert client.counts["recoveries"] == 1

    asyncio.run(exercise())


@pytest.mark.parametrize("name", ["prepare", "execute", "task_prepare", "task_execute"])
def test_no_replay_on_error_or_uncertain_completion(name):
    async def exercise():
        sdk = AsyncMock()
        sdk.list_tools.return_value = page(tool(name))
        sdk.call_tool.side_effect = [
            response({"error": {"code": "inventory_conflict"}}, error=True), TimeoutError(),
        ]
        client = Discovery("progressive")
        await client.load(sdk, HELLO, capabilities=["operations", "tasks"], window=None)
        contract = client.select(name)
        assert (await client.call(contract, {})).isError
        assert sdk.call_tool.await_count == 1
        with pytest.raises(TimeoutError):
            await client.call(contract, {})
        assert sdk.call_tool.await_count == 2 and sdk.list_tools.await_count == 1

    asyncio.run(exercise())


@pytest.mark.parametrize("key", ["capabilities", "bound", "protocol", "catalog_identity", "tools"])
def test_different_catalogs_are_not_comparable(key):
    row = dict(capabilities=GROUPS, bound=True, protocol=HELLO.protocolVersion,
               catalog_identity="original", tools=5)
    with pytest.raises(ValueError, match=key):
        compare(dict(row, mode="full"), {**row, "mode": "progressive", key: None})
