"""Compare full and progressive exposure on paired, disposable MCP stdio sessions."""

import argparse
import asyncio
import json
import platform
import subprocess
import sys
from collections import Counter
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from time import perf_counter_ns

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import aag
from aag.application.service import Ecosystem, parallel_runtime
from aag.contracts.capabilities import tool_names
from aag.interfaces.mcp import create_server
from benchmarks.context_matrix import PROFILES, work_request
from benchmarks.experience import source_digest
from benchmarks.mcp_agents import CORPUS, digest
from benchmarks.progressive_client import (
    Discovery,
    choose_project,
    demands,
    pending,
    project_inputs,
)
from scripts.discovery_check import Counters, Host, configure_window, prepare, snapshot

MODES = ("full", "progressive")
TARGET = "repo-01"
METRICS = b"AAG_COUNTERS "


def serve():
    """Run the ordinary server with #26 counters, reporting only aggregates on stderr."""
    root = Path(sys.argv[1])
    config = {"config_file": root / "operator.toml", "runtime_dir": root / "runtime"}
    if sys.argv[2] == "ecosystem":
        options = {"ecosystem": Ecosystem("demo", **config)}
    else:
        options = {"workspace": root / "repo-00", **config}
    server = create_server(**options, window=sys.argv[3] or None)
    # On Windows Python may spawn "ver" on the first uname lookup. Do this in
    # initialization, before #26 restricts observed child processes to Git.
    platform.system()
    counters = Counters(root)
    sys.addaudithook(counters.audit)
    with counters.measure() as counts:
        asyncio.run(server.run_stdio_async())
    sys.stderr.buffer.write(METRICS + json.dumps(counts).encode() + b"\n")


class Meter:
    """Observe SDK session messages in both directions, including initialize and roots."""

    def __init__(self, stream, counts, direction):
        self.stream, self.counts, self.direction = stream, counts, direction

    async def __aenter__(self):
        await self.stream.__aenter__()
        return self

    async def __aexit__(self, *args):
        return await self.stream.__aexit__(*args)

    def record(self, item):
        if isinstance(item, Exception):
            raise item
        message = item.message
        self.counts[self.direction] += len(
            message.model_dump_json(by_alias=True, exclude_none=True).encode()
        ) + 1  # newline-delimited JSON-RPC
        method = getattr(message.root, "method", None)
        if method:
            self.counts[method] += 1

    async def __aiter__(self):
        async for item in self.stream:
            self.record(item)
            yield item

    async def send(self, item):
        self.record(item)
        await self.stream.send(item)


async def journey(client, window, bound, target):
    """Exact intents only. Every invocation starts with fresh operational data."""
    page, detail = await demands(client, window)
    scope = {} if bound else {"window": window}
    result = await client.call(client.select("workspace_inventory"), {"observe": "auto", **scope})
    assert not result.isError
    inventory = result.structuredContent
    assert inventory["window"] == window and not inventory["suspended"]
    choice, _ = choose_project(inventory, alias=target)
    project = choice.current(inventory)
    assert project["context"]["inventory_generation"] == inventory["generation"]
    assert project["context"]["window"] == window
    if client.available("pending"):
        result, project = await pending(client, project, bound=bound)
        if result.isError:
            raise RuntimeError(result.structuredContent["error"])
        assert not result.structuredContent.get("result", result.structuredContent)["items"]
    if client.available("plan_list"):
        plans = client.select("plan_list")
        result = await client.call(plans, project_inputs(plans, project))
        assert not result.isError, result.structuredContent["error"]
    work = client.select("work_context")
    again = await client.call(work, work_request(work.definition(), "list", window))
    assert not again.isError and again.structuredContent == page
    return "status" if detail else "empty_list"


async def measure(root, paths, groups, bound, mode, window):
    ecosystem = "ecosystem" in groups
    host = Host(paths)
    client = Discovery(mode)
    traffic = Counter()
    server = StdioServerParameters(
        command=sys.executable,
        args=["-B", "-c", "from benchmarks.progressive import serve; serve()", str(root),
              "ecosystem" if ecosystem else "individual", window if bound else ""],
        env={"PYTHONPATH": str(Path(aag.__file__).resolve().parents[1])},
    )

    async def roots(_):
        return await host.list_roots()

    before = snapshot(root)
    rows = {}
    with TemporaryFile() as log:
        start = perf_counter_ns()
        async with (
            stdio_client(server, errlog=log) as (reader, writer),
            ClientSession(Meter(reader, traffic, "server_bytes"), Meter(writer, traffic, "client_bytes"),
                          list_roots_callback=roots, message_handler=client.notification) as session,
        ):
            hello = await session.initialize()
            ready = perf_counter_ns()
            await client.load(session, hello, capabilities=groups, window=window if bound else None)
            listed = perf_counter_ns()
            expected = set(tool_names(ecosystem, {"mcp": {"capabilities": groups}}))
            initial = client.initial
            if mode == "progressive":
                assert isinstance(initial, dict) and all(isinstance(v, str) for v in initial.values())
                assert set(initial) == expected
            else:
                assert {tool["name"] for tool in initial} == expected

            prior, prior_wire = Counter(), Counter()
            for phase in ("cold", "warm"):
                first = len(client.calls)
                begin = perf_counter_ns()
                status = await journey(client, window, bound, TARGET)
                end = perf_counter_ns()
                calls = client.calls[first:]
                first_useful = calls[0]["received_ns"]
                first_exposure = calls[0]["exposure_bytes"]
                for call in calls:
                    del call["received_ns"]
                    del call["exposure_bytes"]
                counts, wire = client.counts - prior, traffic - prior_wire
                prior, prior_wire = client.counts.copy(), traffic.copy()
                assert wire["tools/call"] == len(calls) and not any(c["error"] for c in calls)
                assert wire["tools/list"] == int(phase == "cold")
                assert counts["invalidations"] == counts["recoveries"] == 0
                used = {call["tool"] for call in calls}
                assert counts["loads"] == (len(used) if mode == "progressive" and phase == "cold" else 0)
                assert counts["hits"] + counts["loads"] == len(calls)
                io_bytes = sum(c["io_bytes"] for c in calls)
                exposed = sum(counts[k] for k in ("instructions_bytes", "index_bytes",
                                                 "full_bytes", "loaded_bytes"))
                origin = start if phase == "cold" else begin
                rows[phase] = {
                    "status": status, "calls": calls, "mcp": dict(wire),
                    "mcp_bytes": wire["client_bytes"] + wire["server_bytes"],
                    "additional_lists": wire["tools/list"] - int(phase == "cold"),
                    **{key: counts[key] for key in (
                        "catalog_bytes", "instructions_bytes", "index_bytes", "full_bytes",
                        "loaded_bytes", "selections", "loads", "hits", "invalidations", "recoveries")},
                    "first_exposure_bytes": first_exposure, "exposure_bytes": exposed,
                    "consumer_io_bytes": io_bytes,
                    "consumer_bytes": exposed + io_bytes,
                    "first_useful_ns": first_useful - origin, "execution_ns": end - begin,
                    "total_ns": end - origin, "avoidable_errors": sum(bool(c["error"]) for c in calls),
                    "interventions": 0,
                }
            identity = client.identity
            client.invalidate()
        log.seek(0)
        reports = [json.loads(line[len(METRICS):]) for line in log if line.startswith(METRICS)]
        if not reports:
            log.seek(0)
            raise RuntimeError(log.read().decode(errors="replace")[-1200:])
        operations, = reports
    assert operations["sql_writes"] == 0 and before == snapshot(root)
    assert client.counts["invalidations"] == 1
    return {
        "mode": mode, "capabilities": groups, "bound": bound, "protocol": hello.protocolVersion,
        "catalog_identity": identity, "tools": len(expected), "initialize_ns": ready - start,
        "discovery_ns": listed - ready, "operations": operations, **rows,
        "consumer_bytes": sum(row["consumer_bytes"] for row in rows.values()),
        "mcp_bytes": sum(row["mcp_bytes"] for row in rows.values()),
        "disconnect_invalidations": client.counts["invalidations"],
    }


def compare(full, progressive):
    """Reject mismatched profiles, definitions, inputs, outputs and missing transitions."""
    if (full["mode"], progressive["mode"]) != MODES:
        raise ValueError("Expected full and progressive")
    for key in ("capabilities", "bound", "protocol", "catalog_identity", "tools"):
        if full[key] != progressive[key]:
            raise ValueError(f"Incomparable {key}")
    for phase in ("cold", "warm"):
        left, right = full[phase], progressive[phase]
        if left["calls"] != right["calls"] or left["status"] != right["status"]:
            raise ValueError(f"Different {phase} journey")
        if phase == "cold" and right["first_exposure_bytes"] >= left["first_exposure_bytes"]:
            raise ValueError("First read did not defer contracts")
        if "collaboration" in full["capabilities"] and not any(
            call["tool"] == "plan_list" for call in left["calls"]
        ):
            raise ValueError("Missing advanced read")
    return {key: full[key] - progressive[key] for key in ("consumer_bytes", "mcp_bytes")}


async def matrix(samples, *, empty=False):
    source = Path(aag.__file__).resolve().parents[1]
    fingerprint = source_digest(source)
    cases, fixtures = [], []
    with TemporaryDirectory(prefix="aag-progressive-") as temporary:
        for ecosystem in (False, True):
            start = perf_counter_ns()
            root = Path(temporary).resolve() / ("ecosystem" if ecosystem else "individual")
            extra = ["ecosystem"] if ecosystem else []
            paths, options, _ = prepare(root, CORPUS["projects"], capabilities=["parallel", *extra],
                                        ecosystem=ecosystem)
            window = options["window"]
            if not empty:
                parallel_runtime(**options).request({"schema_version": "1", "window": window,
                                                     "action": "create", "request_id": "fixture"})
            fixtures.append({"ecosystem": ecosystem, "prepare_ns": perf_counter_ns() - start})
            for profile, base in PROFILES.items():
                groups = [*base, *extra]
                start = perf_counter_ns()
                configure_window(root, paths, groups, ecosystem)
                setup = perf_counter_ns() - start
                for bound in (False, True):
                    for sample in range(samples):
                        pair = {}
                        for mode in MODES if sample % 2 == 0 else reversed(MODES):
                            print(f"{sample + 1} {root.name} {bound=} {profile} {mode}", file=sys.stderr)
                            pair[mode] = await measure(root, paths, groups, bound, mode, window)
                            assert pair[mode]["cold"]["status"] == ("empty_list" if empty else "status")
                        delta = compare(**pair)
                        cases.append({"profile": profile, "ecosystem": ecosystem, "bound": bound,
                                      "sample": sample, "configure_ns": setup, **pair, "saved": delta})
    if fingerprint != source_digest(source):
        raise RuntimeError("Source changed during measurement")
    return {
        "mode": "synthetic_consumer_stdio", "python": platform.python_version(),
        "platform": platform.platform(), "mcp": version("mcp"), "python_source_sha256": fingerprint,
        "corpus_sha256": digest(CORPUS), "projects": CORPUS["projects"], "target": TARGET,
        "benchmark_sha256": digest([Path(__file__).with_name(f).read_text(encoding="utf-8")
                                    for f in ("progressive.py", "progressive_client.py")]),
        "empty": empty, "samples": samples, "fixtures": fixtures, "cases": cases,
        "model_context": None, "provider_tokens": None, "provider_credits": None,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=1)
    parser.add_argument("--empty", action="store_true")
    parser.add_argument("--revision")
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("Set --samples to a positive integer")
    revision = args.revision or subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    print(json.dumps({"revision": revision, **asyncio.run(matrix(args.samples, empty=args.empty))}, indent=2))
