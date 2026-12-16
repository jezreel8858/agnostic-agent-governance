"""One disposable check and a plan reopened by two real MCP stdio sessions."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import platform
import sqlite3
import sys
from collections import Counter
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from aag.application.service import GovernanceService, initialize_project

PLAN = "demo"
TASK = "fix"
COUNT = 16


def prepare(root):
    workspace = root / "project"
    workspace.mkdir()
    (root / "operator.toml").touch()
    initialize_project(workspace, "demo")
    with (workspace / ".aag/project.yaml").open("w", encoding="utf-8") as stream:
        stream.write('schema_version: "1"\nproject_id: demo\npack: software-engineering\n'
                     'checks:\n  verify:\n    argv: ["{python}", "-B", "verify.py"]\n')
    (workspace / "answer.txt").write_bytes(b"before")
    (workspace / "verify.py").write_text(
        "from pathlib import Path\nassert Path('answer.txt').read_bytes() == b'after'\n"
        "with open('counter.txt','a') as f: f.write('x')\n", encoding="utf-8")
    service = GovernanceService(workspace, root / "runtime", root / "operator.toml")
    proposal = service.prepare_task({
        "schema_version": "1", "task_id": TASK, "proposal_revision": 1,
        "objective": "Correct the answer", "workflow": "bounded-change",
        "changes": [{"path": "answer.txt", "before_sha256": hashlib.sha256(b"before").hexdigest(),
                     "content": "after"}],
        "checks": [{"name": "verify", "inputs": ["verify.py"]}],
    })
    link = {key: proposal[key] for key in ("task_id", "proposal_revision", "proposal_digest")}
    shared = {"scope": ["answer.txt", "verify.py"], "objective": "Correct the answer",
              "acceptance_criteria": ["Correct"], "validation": ["verify"]}
    service.register_plan({
        "schema_version": "1", "plan_id": PLAN, "plan_revision": 1,
        "baseline": {"repository": "demo", "revision": "fixture"}, "decisions": [],
        "tasks": [{**shared, "task_id": TASK, "bounded_change": link},
                  *[{**shared, "task_id": f"follow{i}", "depends_on": [TASK]} for i in range(1, COUNT)]],
        **shared,
    })
    return service, link


def complete(service, link):
    service.approve_task(TASK, 1, link["proposal_digest"])
    report = service.execute_task(TASK, 1)
    if report["status"] != "completed":
        raise RuntimeError("The disposable check did not complete")


def fixture(root):
    service, link = prepare(root)
    complete(service, link)
    return service


def count_reads(service, baseline):
    """Count only steady-state SQL and explicit fixture file opens, separately from transport."""
    reads = Counter()
    results = {}
    connect = sqlite3.connect
    files = {service.workspace / name for name in ("answer.txt", "verify.py", ".aag/project.yaml")}

    def opened(event, args):
        if event == "open" and isinstance(args[0], str) and Path(args[0]) in files:
            reads["open"] += 1

    def trace(sql):
        if sql.lstrip().upper().startswith("SELECT"):
            reads["select"] += 1

    def traced(*args, **kwargs):
        db = connect(*args, **kwargs)
        db.set_trace_callback(trace)
        return db

    sys.addaudithook(opened)
    sqlite3.connect = traced
    try:
        # Same requested information: plan progress plus named checks, coverage and validity.
        service.plan_status(PLAN)
        task = service.task_status(TASK, 1)
        results["full_plus_task"] = dict(reads)
        reads.clear()
        resumed = service.plan_status(PLAN, view="resume")
        results["resume"] = dict(reads)
        service.task_status(TASK, 1)
        results["resume_plus_task"] = dict(reads)
        if not baseline:
            if "reuse" in resumed:
                raise RuntimeError("Legacy resume must not include reuse")
            for view in ("resume_with_reuse", "guidance"):
                reads.clear()
                report = service.plan_status(PLAN, view=view)
                if view == "resume_with_reuse" and report["resume"] != resumed:
                    raise RuntimeError("Enrichment changed the legacy resume")
                if report["reuse"]["run_ids"] != task["completion"]["run_ids"][1:]:
                    raise RuntimeError("Missing verification references")
                results[view] = dict(reads)
            if results["resume_with_reuse"]["open"] >= min(
                results["full_plus_task"]["open"], results["resume_plus_task"]["open"]
            ):
                raise RuntimeError("Repeated observation in resume_with_reuse")
    finally:
        sqlite3.connect = connect
    return results


def ms(start):
    return round((perf_counter_ns() - start) / 1_000_000, 3)


async def measure(root: Path, baseline: bool) -> dict:
    from mcp import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    params = StdioServerParameters(
        command=sys.executable, cwd=str(root),
        args=["-m", "aag", "--workspace", str(root / "project"), "--runtime-dir", str(root / "runtime"),
              "--config", str(root / "operator.toml"), "mcp"],
        env={"PYTHONPATH": os.pathsep.join(str(Path(p).resolve()) for p in sys.path),
             "PYTHONDONTWRITEBYTECODE": "1"},
    )
    metrics = {}
    startup = []
    saved = None

    async def call(client, key, tool, args):
        start = perf_counter_ns()
        response = await client.call_tool(tool, args)
        elapsed = ms(start)
        data = response.structuredContent
        if response.isError or not data or "error" in data:
            raise RuntimeError(f"Failed {key}")
        volume = len(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode())
        metrics[key] = {"calls": 1, "structured_bytes": volume, "ms": elapsed}
        return data

    for session in range(2):
        start = perf_counter_ns()
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            startup.append(ms(start))
            if session == 0:
                await call(client, "full", "plan_status", {"plan_id": PLAN})
                task = await call(client, "task", "task_status", {"task_id": TASK, "proposal_revision": 1})
                runs = task["completion"]["run_ids"][1:]
                resumed = await call(client, "resume", "plan_status", {"plan_id": PLAN, "view": "resume"})
                for first in ("full", "resume"):
                    metrics[first + "_plus_task"] = {
                        key: metrics[first][key] + metrics["task"][key]
                        for key in ("calls", "structured_bytes")
                    }
                if not baseline:
                    enriched = await call(client, "resume_with_reuse", "plan_status",
                                          {"plan_id": PLAN, "view": "resume_with_reuse"})
                    if enriched["resume"] != resumed or enriched["reuse"]["run_ids"] != runs:
                        raise RuntimeError("Resume, verification and task disagree")
                    advice = await call(client, "guidance", "plan_status", {"plan_id": PLAN, "view": "guidance"})
                    if advice["reuse"]["run_ids"] != runs:
                        raise RuntimeError("Guidance and task disagree")
                    saved = await call(client, "handoff", "plan_status", {"plan_id": PLAN, "view": "handoff"})
            elif baseline:
                await call(client, "resume_again", "plan_status", {"plan_id": PLAN, "view": "resume"})
            else:
                fresh = await call(client, "check", "plan_status",
                                   {"plan_id": PLAN, "view": "handoff", "handoff": saved})
                if fresh["status"] != "current" or fresh["guidance"]["reuse"]["run_ids"] != runs:
                    raise RuntimeError("New process did not confirm the exact checks")
                if metrics["handoff"]["structured_bytes"] >= metrics["full"]["structured_bytes"]:
                    raise RuntimeError("Expected a compact handoff for this corpus")
    return {"startup_through_initialize_ms": startup, "queries": metrics}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", default="working-tree")
    parser.add_argument("--baseline", action="store_true", help="Use only the pre-evolution API")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="aag retomada ç ") as tmp:
        root = Path(tmp).resolve()
        service = fixture(root)
        reads = count_reads(service, args.baseline)
        transport = asyncio.run(measure(root, args.baseline))
        if (service.workspace / "counter.txt").read_text() != "x":
            raise RuntimeError("A check was repeated")
        print(json.dumps({
            "revision": args.revision, "baseline": args.baseline, "tasks": COUNT, "check_executions": 1,
            "python": platform.python_version(), "platform": platform.system(), "mcp": version("mcp"),
            "facade_reads": reads, "mcp_stdio": transport,
        }, indent=2))


if __name__ == "__main__":
    main()
