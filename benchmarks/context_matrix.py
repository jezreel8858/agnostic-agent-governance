"""Synthetic FastMCP context costs. Run with python -B -m benchmarks.context_matrix."""

import argparse
import asyncio
import json
import platform
import sys
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from types import SimpleNamespace
from unittest.mock import patch

from mcp.types import CallToolResult

import aag
from aag.application.service import parallel_runtime
from aag.contracts.capabilities import tool_names
from aag.interfaces.mcp import create_server
from benchmarks.experience import size, source_digest
from benchmarks.mcp_catalog import CAPABILITIES, catalog_metrics
from scripts.discovery_check import (
    Counters,
    Host,
    admit,
    configure_window,
    prepare,
    repositories,
    snapshot,
)

PROFILES = {
    "parallel": ["parallel"],
    "operations": ["parallel", "operations"],
    "full": [group for group in CAPABILITIES if group != "ecosystem"],
}
SIZES = (1, 11, 30, 64)
LIST = {"method": "tools/list"}


def work_request(tool, action, window, **values):
    """Build only the keys required by the published action variant."""
    schema = tool["inputSchema"]["properties"]["request"]
    case, = [v for v in schema["oneOf"] if v["properties"]["action"]["const"] == action]
    fields = {**schema["properties"], **case["properties"]}
    required = [*schema["required"], *case["required"]]
    values["window"] = window
    request = {k: fields[k]["const"] if "const" in fields[k] else values[k] for k in required}
    assert request["schema_version"] == "1"
    return {"request": request}


async def catalog(server):
    start = perf_counter_ns()
    definitions = await server.list_tools()
    listed = perf_counter_ns()
    tools = [t.model_dump(mode="json", by_alias=True, exclude_none=True) for t in definitions]
    result_bytes = size({"tools": tools})
    return tools, {
        "list_tools_ns": listed - start, "serialize_ns": perf_counter_ns() - listed,
        "request_bytes": size(LIST), "result_bytes": result_bytes,
    }


def response_metrics(result):
    start = perf_counter_ns()
    payload = result.model_dump(mode="json", by_alias=True, exclude_none=True)
    result_bytes = size(payload)
    duration = perf_counter_ns() - start
    content = payload["content"]
    structured = payload["structuredContent"]
    duplicate = False
    if len(content) == 1 and content[0]["type"] == "text":
        try:
            duplicate = json.loads(content[0]["text"]) == structured
        except ValueError:
            pass
    return {
        "result_bytes": result_bytes, "serialize_ns": duration,
        "content_bytes": size(content), "structured_bytes": size(structured),
        "text_repeats_structured": duplicate,
    }


async def exercise(server, host, counters, tools, window, bound, ecosystem, start, stale):
    """One scripted consumer. Fault cases are intentional inputs, never effect replays."""
    events = {}
    scope = {} if bound else {"window": window}
    inventory = {"observe": "auto", **scope}

    async def call(step, name, inputs, expected=None):
        before = host.calls
        assert name in tools and step not in events
        request = {"method": "tools/call", "params": {"name": name, "arguments": inputs}}
        with counters.measure() as counts:
            sent = perf_counter_ns()
            result = await server.call_tool(name, inputs)
            duration = perf_counter_ns() - sent
        if isinstance(result, tuple):
            result = CallToolResult(content=result[0], structuredContent=result[1])
        data = result.structuredContent
        code = data["error"]["code"] if result.isError else None
        assert code == expected, (step, code)
        events[step] = {
            "name": name, "duration_ns": duration, "error": code, "request_bytes": size(request),
            **response_metrics(result), "host_calls": host.calls - before, **counts,
        }
        assert counts["sql_writes"] == 0
        if name != "pending" or expected:
            assert counts["writes"] == counts["sqlite_rw"] == counts["services"] == 0
        if name == "workspace_inventory":
            assert data["window"] == window and not data["suspended"]
            assert len(data["projects"]) == len(host.roots)
            assert not data["observation"]["changed"] and data["observation"]["available"]
            assert counts["scans"] == 0 and counts["inventories"] == 1
            assert counts["git"] == len(host.roots)
            events[step]["cached"] = data["observation"]["cached"]
        if expected:
            assert not data["error"]["operator_action_required"]
            return data["error"]["remediation"]
        if name == "pending":
            if ecosystem:
                assert data["project_ref"] == inputs["project_ref"]
                data = data["result"]
            assert data["items"] == []
        return data

    first = await call("inventory", "workspace_inventory", inventory)
    useful = perf_counter_ns() - start
    repeat = await call("repeat", "workspace_inventory", inventory)
    assert not events["inventory"]["cached"] and events["inventory"]["host_calls"] == 1
    assert events["repeat"]["cached"] and events["repeat"]["host_calls"] == 0
    assert repeat["projects"] == first["projects"]
    assert len({p["project_ref"] for p in first["projects"]}) == len(host.roots)
    assert {p["alias"] for p in first["projects"]} == {f"repo-{i:02d}" for i in range(len(host.roots))}
    project, = [p for p in first["projects"] if p["alias"] == "repo-00"]
    route = {"project_ref": project["project_ref"]} if ecosystem else {}
    if "pending" in tools:
        await call("pending", "pending", {"work_context": project["context"], **route})

    tool = tools["work_context"]
    query = work_request(tool, "list", window)
    assert query["request"] == {"schema_version": "1", "action": "list", **scope}
    page = await call("list", "work_context", query)
    assert not page["has_more"]
    assert bool(page["items"]) == (len(host.roots) > 1)
    if page["items"]:
        item, = page["items"]
        status = work_request(tool, "status", window, **item)
        detail = await call("status", "work_context", status)
        assert detail["work_id"] == item["work_id"]
    missing = {"request": {"action": "list", **scope}}
    hint = await call("missing_version", "work_context", missing, "unsupported_schema_version")
    assert 'schema_version "1"' in hint
    corrected = await call("correct_version", "work_context", query)
    assert corrected == page

    if "pending" in tools:
        prior = stale["context"]
        assert prior["window"] == window and prior["project_ref"] == project["project_ref"]
        hint = await call("conflict", "pending", {"work_context": prior, **route}, "inventory_conflict")
        assert "workspace_inventory" in hint and "once" in hint
        assert ("omit window" if bound else "window=work_context.window") in hint
        current = await call("reread", "workspace_inventory", inventory)
        match, = [row for row in current["projects"] if row["project_id"] == stale["project_id"]
                  and row["project_ref"] == prior["project_ref"]]
        assert current["generation"] > prior["inventory_generation"]
        assert match["context"] == {**prior, "inventory_generation": current["generation"]}
        await call("retry", "pending", {"work_context": match["context"], **route})
    return events, useful


async def measure(root, paths, options, profile, groups, bound, stale, counters):
    ecosystem = "ecosystem" in options
    host = Host(paths)
    window = options["window"]
    start = perf_counter_ns()
    server = create_server(**{**options, "window": window if bound else None})
    created = perf_counter_ns() - start
    tools, initial = await catalog(server)
    names = {t["name"]: t for t in tools}
    assert set(names) == set(tool_names(ecosystem, {"mcp": {"capabilities": groups}}))
    instructions = len((server.instructions or "").encode())
    before = snapshot(root)
    reading = perf_counter_ns()
    with patch.object(server, "get_context", return_value=SimpleNamespace(session=host)):
        events, useful = await exercise(server, host, counters, names, window, bound, ecosystem, reading, stale)
    assert before == snapshot(root), "Synthetic reads changed the fixture"
    again, additional = await catalog(server)
    assert again == tools
    used = {event["name"] for event in events.values()}
    unused = [tool for tool in tools if tool["name"] not in used]
    metrics = catalog_metrics(tools)
    if bound:
        # Per-definition budget observed in #25. A repeated common field scales with tool count.
        assert metrics["context_argument_bytes"] <= 568 * metrics["project_tools"]
    pending = "pending" in names
    recoveries = 1 + int(pending)
    assert len(events) == 5 + int("status" in events) + 4 * int(pending)
    assert sum(bool(event["error"]) for event in events.values()) == recoveries
    return {
        "projects": len(paths), "ecosystem": ecosystem, "bound": bound, "profile": profile,
        "capabilities": groups, "instructions_bytes": instructions, **metrics,
        "unused_tools": len(unused), "unused_definition_bytes": sum(map(size, unused)),
        "create_server_ns": created, "discovery": initial, "additional_discovery": additional,
        "first_useful_ns": created + initial["list_tools_ns"] + initial["serialize_ns"] + useful,
        "pending": "ok" if pending else "not_enabled", "conflict": "ok" if pending else "not_applicable",
        "status": "ok" if "status" in events else "empty_list", "calls": len(events),
        "recoveries": recoveries, "expected_errors": recoveries, "interventions": 0,
        "scenario_bytes": instructions + sum(
            event["request_bytes"] + event["result_bytes"] for event in [initial, *events.values()]
        ),
        "operations": events,
    }


def previous_inventory(root, options, project):
    """Capture a real issued context before the operator changes the source."""
    windows = parallel_runtime(**options).windows
    inventory = root / "operator.json"
    inventory.write_text(json.dumps({
        "schema_version": "1", "complete": True, "folders": [{"path": str(project)}],
    }), encoding="utf-8")
    windows.sync(source="inventory", inventory=inventory)
    item, = windows.inventory(windows.selected())["projects"]
    windows.sync(source="registry")
    return item


async def isolation(root):
    paths, options, _ = prepare(root, 2, capabilities=PROFILES["operations"])
    other = {**options, "window": "other", "workspace": paths[1]}
    windows = parallel_runtime(**other).windows
    windows.setup(paths[1])
    admit(windows, paths[1:])
    left, right = create_server(**options), create_server(**other)
    before = snapshot(root)
    with (
        patch.object(left, "get_context", return_value=SimpleNamespace(session=Host(paths))),
        patch.object(right, "get_context", return_value=SimpleNamespace(session=Host(paths[1:]))),
    ):
        (_, a), (_, b) = await asyncio.gather(
            left.call_tool("workspace_inventory", {"observe": "auto"}),
            right.call_tool("workspace_inventory", {"observe": "auto"}),
        )
        assert {p["alias"] for p in a["projects"]} == {"repo-00", "repo-01"}
        assert [p["alias"] for p in b["projects"]] == ["repo-01"]
        selected, = [p["context"] for p in a["projects"] if p["alias"] == "repo-01"]
        other_context = b["projects"][0]["context"]
        assert selected["window"] == "pilot" and other_context["window"] == "other"
        assert selected["project_ref"] != other_context["project_ref"]
        for server, valid, foreign in ((left, selected, other_context), (right, other_context, selected)):
            _, answer = await server.call_tool("pending", {"work_context": valid})
            assert answer["items"] == []
            for inputs, code in (({}, "work_context_required"), ({"work_context": foreign}, "window_mismatch")):
                refusal = await server.call_tool("pending", inputs)
                assert refusal.isError and refusal.structuredContent["error"]["code"] == code
    assert before == snapshot(root)
    return {"windows": 2, "inventories": 2, "pending": 2, "implicit_rejected": 2, "cross_rejected": 2}


async def matrix(sizes):
    source = Path(aag.__file__).resolve().parents[1]
    digest = source_digest(source)
    rows, fixtures = [], []
    with TemporaryDirectory(prefix="aag-context-") as temporary:
        home = Path(temporary).resolve()
        counters = Counters(home)
        sys.addaudithook(counters.audit)
        for ecosystem in (False, True):
            extra = ["ecosystem"] if ecosystem else []
            root = home / ("ecosystem" if ecosystem else "individual")
            for count in sizes:
                start = perf_counter_ns()
                if count == 1:
                    paths, options, _ = prepare(root, 1, capabilities=["parallel", *extra], ecosystem=ecosystem)
                    stale = previous_inventory(root, options, paths[0])
                else:
                    batch = repositories(root, len(paths), count)
                    paths.extend(batch)
                    options = configure_window(root, paths, ["parallel", *extra], ecosystem)
                    runtime = parallel_runtime(**options)
                    admit(runtime.windows, batch)
                    runtime.request({"schema_version": "1", "window": options["window"],
                                     "action": "create", "request_id": "fixture"})
                fixtures.append({"ecosystem": ecosystem, "projects": count,
                                 "prepare_ns": perf_counter_ns() - start})
                for profile, base in PROFILES.items():
                    groups = [*base, *extra]
                    for bound in (False, True):
                        options = configure_window(root, paths, groups, ecosystem)
                        rows.append(await measure(root, paths, options, profile, groups, bound, stale, counters))
        isolated = await isolation(home / "isolation")
    if digest != source_digest(source):
        raise RuntimeError("Source changed while measuring. Repeat on a stable checkout.")
    return {
        "mode": "synthetic_fastmcp_in_process", "python": platform.python_version(),
        "mcp": version("mcp"), "platform": platform.system(), "python_source_sha256": digest,
        "cases": rows, "fixtures": fixtures, "isolation": isolated,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="Measure all profiles with one project.")
    args = parser.parse_args()
    print(json.dumps(asyncio.run(matrix(SIZES[:1] if args.smoke else SIZES)), indent=2))
