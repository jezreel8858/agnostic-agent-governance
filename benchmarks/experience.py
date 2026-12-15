"""Offline CLI/MCP comparison. No IDE, network provider, tokens or billing inference."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import platform
import sqlite3
import statistics
import subprocess
import sys
from collections import Counter
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

SIZES = (1, 16, 64)


def source_digest(source: Path) -> str:
    """Fingerprint the measured Python implementation, independent of checkout line endings."""
    files = {p.relative_to(source).as_posix(): hashlib.sha256(
        p.read_text(encoding="utf-8").encode("utf-8")
    ).hexdigest() for p in (source / "aag").rglob("*.py")}
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def plan(n: int) -> dict:
    shared = {"scope": ["answer.txt"], "objective": "Correct the answer",
              "validation": ["Check the result"], "acceptance_criteria": ["Answer is exact"]}
    return {
        "schema_version": "1", "plan_id": f"p{n}", "plan_revision": 1,
        "baseline": {"repository": "demo", "revision": "base"}, "decisions": [],
        "tasks": [{"task_id": f"fix{i}", **shared} for i in range(n)], **shared,
    }


def size(data: object) -> int:
    return len(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode())


def count_reads(root: Path) -> dict:
    """Separate process. Avoid charging instrumentation overhead to transport timings."""
    from aag.application.service import GovernanceService

    service = GovernanceService(root / "project", root / "runtime", root / "config.toml")
    reads = Counter()
    measurements = {}
    connect = sqlite3.connect

    def trace(sql):
        if sql.lstrip().upper().startswith("SELECT"):
            reads["sql_select"] += 1

    def traced(*args, **kwargs):
        db = connect(*args, **kwargs)
        db.set_trace_callback(trace)
        return db

    def opened(event, args):
        if event == "open" and isinstance(args[0], str) and Path(args[0]).name == "answer.txt":
            reads["input_open"] += 1

    sqlite3.connect = traced
    sys.addaudithook(opened)

    def sample(name, fn, *args, **kwargs):
        reads.clear()
        fn(*args, **kwargs)
        measurements[name] = {"sql_select": reads["sql_select"], "input_open": reads["input_open"]}

    if hasattr(service, "plan_list"):
        sample("list", service.plan_list)
    for n in SIZES:
        sample(f"full_{n}", service.plan_status, f"p{n}")
        if hasattr(service, "plan_list"):
            sample(f"resume_{n}", service.plan_status, f"p{n}", view="resume")
    service.record_plan({"schema_version": "1", "plan_id": "p64", "plan_revision": 1,
                         "record_id": "r", "expected_version": 0, "kind": "implementation",
                         "task_id": "fix0", "summary": "Synthetic observation"})
    sample("full_64_with_fact", service.plan_status, "p64")
    if hasattr(service, "plan_list"):
        sample("list_with_fact", service.plan_list)
        sample("resume_64_with_fact", service.plan_status, "p64", view="resume")
        assert measurements["list_with_fact"]["input_open"] == 0
        assert measurements["resume_64_with_fact"] == measurements["full_64_with_fact"]
    return measurements


def elapsed(start: int) -> float:
    return (perf_counter_ns() - start) / 1_000_000


async def measure(root: Path, source: Path, ecosystem: bool, profile: str) -> dict:
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    project = root / "project"
    (project / ".aag").mkdir(parents=True)
    (project / ".aag/project.yaml").write_text(
        'schema_version: "1"\nproject_id: demo\npack: software-engineering\nchecks: {}\n', encoding="utf-8")
    (project / "answer.txt").write_text("fixture", encoding="utf-8")
    config = root / "config.toml"
    settings = '[ecosystems.demo.projects]\napi="project"\n' if ecosystem else ""
    if profile == "local":
        settings += '[mcp]\ncapabilities=["operations","tasks","collaboration","ecosystem"]\n'
    config.write_text(settings, encoding="utf-8")
    selector = ["--ecosystem", "demo"] if ecosystem else ["--workspace", str(project)]
    env = {"PYTHONPATH": str(source), "PYTHONDONTWRITEBYTECODE": "1"}
    params = StdioServerParameters(
        command=sys.executable, cwd=str(root), env=env,
        args=["-m", "aag", *selector, "--runtime-dir", str(root / "runtime"), "--config", str(config), "mcp"],
    )
    result = {"tool_calls": 0}
    start = perf_counter_ns()
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        result["spawn_ms"] = elapsed(start)
        start = perf_counter_ns()
        hello = await client.initialize()
        result["initialize_ms"] = elapsed(start)
        result["instruction_bytes"] = len((hello.instructions or "").encode())
        start = perf_counter_ns()
        tools = (await client.list_tools()).tools
        result["tools_ms"] = elapsed(start)
        names = {t.name for t in tools}
        result["tool_count"] = len(names)
        result["schema_bytes"] = size([t.model_dump(mode="json", by_alias=True, exclude_none=True) for t in tools])
        result["knowledge_tools"] = len([name for name in names if name.startswith("consultation_")])
        assert (result["knowledge_tools"] == 0) == (profile == "local")
        assert ("plan_list" in names) == (profile != "baseline")
        project_args = {}

        async def call(tool: str, metric: str | None = None, **args):
            start = perf_counter_ns()
            response = await client.call_tool(tool, {**args, **project_args})
            duration = elapsed(start)
            result["tool_calls"] += 1
            if response.isError or not response.structuredContent or "error" in response.structuredContent:
                raise RuntimeError(f"Unexpected failure of {tool}")
            data = response.structuredContent
            if metric:
                result[metric + "_ms"] = duration
                result[metric + "_bytes"] = size(data)
            return data["result"] if project_args else data

        if ecosystem:
            projects = await call("ecosystem_projects")
            project_args = {"project_ref": projects["projects"][0]["project_ref"]}
        for n in SIZES:
            await call("plan_register", plan=plan(n))
        if "plan_list" in names:
            page = await call("plan_list", "list")
            assert len(page["plans"]) == len(SIZES)
        for n in SIZES:
            query = {"plan_id": f"p{n}"}
            full = await call("plan_status", f"full_{n}", **query)
            await call("plan_status", f"focal_{n}", **query, task_id="fix0")
            if "plan_list" in names:
                resume = await call("plan_status", f"resume_{n}", **query, view="resume")
                assert resume["next_task_id"] == full["next_task_id"]
                if n >= 16:
                    assert result[f"resume_{n}_bytes"] < result[f"full_{n}_bytes"]
        run = await call("prepare", request={
            "schema_version": "1", "request_id": "read", "capability": "workspace.read",
            "effect": "read", "targets": ["answer.txt"], "parameters": {},
        })
        await call("run_status", "run_full", run_id=run["run_id"])
        if "plan_list" in names:
            await call("run_status", "run_compact", run_id=run["run_id"], view="compact")
            assert result["run_compact_bytes"] < result["run_full_bytes"]
    return result


def summarize(samples: list[dict]) -> dict:
    summary = {}
    for key in samples[0]:
        numbers = sorted(row[key] for row in samples)
        median = round(statistics.median(numbers), 3)
        summary[key] = {"median": median} if key.endswith("_ms") else median
        if key.endswith("_ms") and len(numbers) >= 20:
            summary[key]["p95"] = round(numbers[math.ceil(0.95 * len(numbers)) - 1], 3)
    return summary


async def benchmark(args) -> dict:
    results, reads = {}, {}
    source = args.source.resolve()
    digest = source_digest(source)
    for ecosystem in (False, True):
        for profile in (["baseline"] if args.baseline else ["default", "local"]):
            samples = []
            key = ("ecosystem" if ecosystem else "individual") + "_" + profile
            for index in range(args.warmup + args.samples):
                with TemporaryDirectory(prefix="aag experiência ") as tmp:
                    root = Path(tmp)
                    async with asyncio.timeout(120):
                        row = await measure(root, source, ecosystem, profile)
                    if index >= args.warmup:
                        samples.append(row)
                    if not reads and index == args.warmup:
                        child = subprocess.run(
                            [sys.executable, str(Path(__file__).resolve()), "--count", str(root)],
                            env={**os.environ, "PYTHONPATH": str(source), "PYTHONDONTWRITEBYTECODE": "1"},
                            cwd=root, capture_output=True, text=True, check=True, timeout=120,
                        )
                        reads = json.loads(child.stdout)
            results[key] = summarize(samples)
    if source_digest(source) != digest:
        raise RuntimeError("Source changed while measuring. Repeat on a stable checkout.")
    return {"revision": args.revision, "python_source_sha256": digest,
            "python": platform.python_version(), "platform": platform.system(),
            "mcp": version("mcp"), "samples": args.samples, "warmup": args.warmup,
            "profiles": results, "individual_facade_reads": reads}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[1] / "src")
    parser.add_argument("--baseline", action="store_true", help="Measure the pre-DX legacy API only")
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--warmup", type=int, default=1)
    parser.add_argument("--revision", default="working-tree")
    parser.add_argument("--count", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.count:
        print(json.dumps(count_reads(args.count)))
        return
    if args.samples < 1 or args.warmup < 0 or not (args.source / "aag/__init__.py").is_file():
        parser.error("Pass a valid src directory, positive sample count and non-negative warmup")
    print(json.dumps(asyncio.run(benchmark(args)), indent=2))


if __name__ == "__main__":
    main()
