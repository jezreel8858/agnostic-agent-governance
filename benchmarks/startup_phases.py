"""Separate instrumented process. No instrumentation or additional I/O on production stdio."""

import json
import os
import subprocess
import sys
from pathlib import Path
from time import perf_counter_ns as clock

entry = clock()


def measure(python, env, root, anchor, config):
    """Use the same interpreter flags, sys.path and synthetic window as the SDK trial."""
    start = clock()
    run = subprocess.run([*python, "-X", "importtime", str(Path(__file__).resolve()),
                          str(anchor), str(config)], cwd=root, env={**os.environ, **env},
                         timeout=120, capture_output=True, check=True)
    result = json.loads(run.stdout)
    result["launch_to_python_ns"] = result.pop("entry") - start
    result["imports_cumulative_us"] = {}
    for line in run.stderr.decode(errors="replace").splitlines():
        parts = line.split("|")
        if len(parts) == 3 and parts[2].strip() in {
            "aag.application.service", "aag.interfaces.cli", "aag.interfaces.mcp", "jsonschema",
            "mcp.server.fastmcp", "aag.adapters.hosts", "aag.application.project", "yaml",
        } and parts[1].strip().isdigit():
            result["imports_cumulative_us"][parts[2].strip()] = int(parts[1])
    return result


def profile(anchor, config):
    from importlib.machinery import SourceFileLoader

    # This disposable diagnostic interpreter alone records source compilation.
    # No module names beyond the fixed importtime allowlist leave the process.
    compiled = {"count": 0, "duration_ns": 0}
    original = SourceFileLoader.source_to_code

    def compile_source(self, *args, **kwargs):
        before = clock()
        result = original(self, *args, **kwargs)
        compiled["duration_ns"] += clock() - before
        compiled["count"] += 1
        return result

    SourceFileLoader.source_to_code = compile_source
    start = clock()
    from aag.interfaces import cli, mcp  # noqa: F401

    timings = {"entry": entry, "aag_imports_ns": clock() - start}
    start = clock()
    from mcp.server.fastmcp import FastMCP  # noqa: F401

    timings["sdk_imports_ns"] = clock() - start
    import asyncio
    import sqlite3
    from contextlib import ExitStack
    from unittest.mock import patch

    from aag.adapters import worktrees
    from aag.application.windows import Windows
    from aag.contracts.validation import validate

    def timed(key, fn, *args, **kwargs):
        start = clock()
        result = fn(*args, **kwargs)
        timings[key] = timings.get(key, 0) + clock() - start
        return result

    def record(owner, name, key):
        original = getattr(owner, name)

        def wrapped(*args, **kwargs):
            return timed(key, original, *args, **kwargs)

        return patch.object(owner, name, wrapped)

    async def exercise():
        # Independent first validation of a real input, before catalog projections.
        value = {"schema_version": "1", "action": "list", "window": "pilot"}
        timed("first_validation_ns", validate, "work_request", value)
        timed("repeat_validation_ns", validate, "work_request", value)
        server = timed("server_ns", mcp.create_server, workspace=anchor, config_file=config,
                       window="pilot")
        for key in ("catalog_ns", "repeat_catalog_ns"):
            start = clock()
            tools = await server.list_tools()
            timings[key] = clock() - start
            start = clock()
            for tool in tools:
                tool.model_dump_json(by_alias=True, exclude_none=True)
            timings[key.removesuffix("_ns") + "_serialize_ns"] = clock() - start
        result = await server.call_tool("workspace_inventory", {"observe": "auto"})
        project, = [p for p in result[1]["projects"] if p["alias"] == anchor.name]
        pending = await server.call_tool("pending", {"work_context": project["context"]})
        assert isinstance(pending, tuple)

    with ExitStack() as stack:
        for owner, name, key in [
            (mcp, "operator_settings", "settings_ns"),
            (mcp, "resolve_paths", "paths_ns"),
            (mcp.GovernanceService, "__init__", "service_ns"),
            (Windows, "bind_scope", "binding_ns"),
            (worktrees, "_git", "git_worker_ns"),
            (sqlite3, "connect", "sqlite_open_ns"),
        ]:
            stack.enter_context(record(owner, name, key))
        asyncio.run(exercise())
    timings["source_compilation"] = compiled
    print(json.dumps(timings))


if __name__ == "__main__":
    profile(Path(sys.argv[1]), Path(sys.argv[2]))
