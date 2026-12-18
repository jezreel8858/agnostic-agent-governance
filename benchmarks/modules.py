"""Compare demand lists and one explicit specialist with identical MCP settings."""

import asyncio
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from types import SimpleNamespace
from unittest.mock import patch

from mcp.types import CallToolResult

from aag.adapters.storage import modules
from aag.application.service import GovernanceService
from aag.interfaces.mcp import create_server
from benchmarks.context_matrix import response_metrics
from benchmarks.experience import size
from benchmarks.progressive_client import Discovery, demands, project_inputs
from scripts.discovery_check import prepare

KINDS = {"agent": 15, "workflow": 30, "prompt": 100, "skill": 50}
EXAMPLE = Path(__file__).resolve().parents[1] / "examples/modules/team-java"


def synthetic(root):
    """Build valid resources from a public example outside every measured interval."""
    root.mkdir()
    meta = json.loads((EXAMPLE / "manifest.json").read_bytes())
    templates = meta.pop("resources")
    resources = []
    for row in templates:
        body = json.loads((EXAMPLE / (row["id"] + ".json")).read_bytes())
        kind = row["kind"]
        for n in range(KINDS[kind]):
            key = f"{kind}-{n}"
            raw = json.dumps(dict(body, id=key), ensure_ascii=False).encode()
            (root / (key + ".json")).write_bytes(raw)
            resources.append(dict(row, id=key, digest=sha256(raw).hexdigest()))
    manifest = dict(meta, id="large", resources=resources)
    (root / "manifest.json").write_bytes(json.dumps(manifest).encode())
    return root


def select(svc, case, home):
    def publish(action, **args):
        plan = svc.modules("project").change(action, **args)
        result = svc.modules("project").change(action, confirm=plan["plan_digest"], **args)
        assert result["status"] in {"applied", "unchanged"}
        return result

    if case in ("disabled", "private", "large"):
        root = synthetic(home / "large") if case == "large" else EXAMPLE
        inspected = publish("import", source=root)["inspection"]
        name = inspected["manifest"]["id"]
        publish("approve", module=name, digest=inspected["digest"])
        if case != "disabled":
            publish("enable", profile="custom", selectors=[name])
    elif case == "partial":
        publish("enable", profile="custom", selectors=["aag-agents/aag-reviewer",
                                                       "aag-workflows/feature", "aag-prompts/prepare-implementation"])
    elif case != "essential":
        publish("enable", profile=case)


class Session:
    """SDK-shaped in-process adapter. Count serialized payloads, excluding framing."""

    def __init__(self, server):
        self.server = server
        self.volume = 0

    async def list_tools(self, params=None):
        tools = await self.server.list_tools()
        self.volume += size({"method": "tools/list"}) + size({
            "tools": [tool.model_dump(mode="json", by_alias=True, exclude_none=True) for tool in tools]})
        return SimpleNamespace(tools=tools, nextCursor=None)

    async def call_tool(self, name, arguments):
        result = await self.server.call_tool(name, arguments)
        if isinstance(result, tuple):
            result = CallToolResult(content=result[0], structuredContent=result[1])
        assert not result.isError, result.structuredContent
        self.volume += response_metrics(result)["result_bytes"] + size(
            {"method": "tools/call", "params": {"name": name, "arguments": arguments}})
        return result


async def measure(options, groups, case, bound):
    window = options["window"]
    ecosystem = "ecosystem" in options
    reads = []
    original = modules._read

    def observed(path, kind, expected=None, **kwargs):
        reads.append((kind, path.name, path.stat().st_size))
        return original(path, kind, expected, **kwargs)

    with patch.object(modules, "_read", observed):
        start = perf_counter_ns()
        server = create_server(**dict(options, window=window if bound else None))
        session = Session(server)
        startup = perf_counter_ns() - start
        client = Discovery("progressive")
        hello = SimpleNamespace(instructions=server.instructions, protocolVersion="local")
        await client.load(session, hello, capabilities=groups, window=window)
        discovery = perf_counter_ns() - start - startup
        await demands(client, window)
        useful = perf_counter_ns() - start
        first_bytes = session.volume + client.counts["instructions_bytes"]
        warm = perf_counter_ns()
        await demands(client, window)
        repeated = perf_counter_ns() - warm
        assert not reads and len(client.calls) == 2
        events = dict(case=case, ecosystem=ecosystem, bound=bound, startup_ns=startup,
                      discovery_ns=discovery, first_useful_ns=useful, warm_list_ns=repeated,
                      catalog_bytes=client.counts["catalog_bytes"], index_bytes=client.counts["index_bytes"],
                      simple_volume=first_bytes, simple_module_reads=len(reads))
        inventory = client.select("workspace_inventory")
        args = {} if bound else {"window": window}
        reply = await client.call(inventory, args)
        tool = client.select("module_read")
        route = project_inputs(tool, reply.structuredContent["projects"][0])
        timed = perf_counter_ns()
        listed = (await client.call(tool, route)).structuredContent
        data = listed["result"] if ecosystem else listed
        events.update(metadata_bytes=size(data), enabled=data["total"], source=data["source"],
                      metadata_reads=len(reads), metadata_bytes_read=sum(n for _, _, n in reads),
                      list_modules_ns=perf_counter_ns() - timed)
        assert all(kind == "module_manifest" for kind, _, _ in reads)
        key = {"large": "agent-0", "private": "java-review"}.get(case, "aag-reviewer")
        delivered = []
        if data["enabled"]:
            assert any(row["id"] == key for row in data["enabled"])
            for step in ("cold", "warm"):
                previous = len(reads)
                timed = perf_counter_ns()
                reply = await client.call(tool, dict(route, resource=key, selection_id=data["selection"]))
                events[step + "_body_ns"] = perf_counter_ns() - timed
                report = reply.structuredContent
                body = (report["result"] if ecosystem else report)["body"]
                assert body["id"] == key
                events[step + "_reads"] = len(reads) - previous
                events[step + "_bytes_read"] = sum(n for _, _, n in reads[previous:])
                bodies = [name for kind, name, _ in reads[previous:] if kind == "module_resource"]
                assert bodies == [key + ".json"]
                delivered.append(size(body))
        events.update(calls=len(client.calls), catalog_calls=client.counts["list_calls"],
                      session_volume=session.volume + client.counts["instructions_bytes"],
                      body_bytes=delivered, exposure_bytes=client.exposure_bytes,
                      module_file_reads=len(reads), module_bytes_read=sum(n for _, _, n in reads))
        assert events["metadata_bytes"] < 8192 and max(delivered, default=0) < 2048
        return events


PROFILES = ("essential", "disabled", "partial", "engineering", "private", "large")


async def matrix(ecosystems=(False, True), profiles=PROFILES):
    results = []
    for eco in ecosystems:
        groups = ["parallel", "modules"] + (["ecosystem"] if eco else [])
        for case in profiles:
            # A fresh runtime includes its own operator, receipts, approvals and workspace.
            # Both servers read the same immutable starting selection for this case.
            with TemporaryDirectory(prefix="aag-modules-") as tmp:
                root = Path(tmp).resolve() / "case"
                start = perf_counter_ns()
                paths, options, _ = prepare(root, 1, capabilities=groups, ecosystem=eco)
                svc = GovernanceService(paths[0], root / "runtime", root / "operator.toml")
                fixture = perf_counter_ns() - start
                start = perf_counter_ns()
                select(svc, case, root)
                setup = perf_counter_ns() - start
                for bound in (False, True):
                    row = await measure(options, groups, case, bound)
                    results.append(dict(row, fixture_ns=fixture, setup_ns=setup))
    return {"mode": "in_process_fastmcp", "cases": results, "provider_telemetry": None}


if __name__ == "__main__":
    print(json.dumps(asyncio.run(matrix())))
