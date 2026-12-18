"""F11 consumer benchmark. Run python -B -m scripts.discovery_check with the MCP extra.

Measure one FastMCP tool call per observation, excluding startup and fixture creation.
Only the roots provider is synthetic. The separate onboarding check exercises stdio.
"""

import asyncio
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections import Counter
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from mcp.types import CallToolResult, ListRootsResult, Root

from aag.application.service import Ecosystem, GovernanceService, parallel_runtime
from aag.application.windows import Windows
from aag.interfaces.mcp import create_server


class Host:
    def __init__(self, folders):
        self.roots = [Root(uri=folder.as_uri()) for folder in folders]
        self.calls = 0

    def check_client_capability(self, capability):
        return capability.roots is not None

    async def list_roots(self):
        self.calls += 1
        return ListRootsResult(roots=self.roots)


class Counters:
    """Count CPython audit events during a tool call, never retaining paths or arguments."""

    def __init__(self, root):
        self.prefix = os.path.normcase(str(root) + os.sep)
        self.active = None

    def audit(self, event, args):
        counts = self.active
        if counts is None:
            return
        if event == "subprocess.Popen":
            # On Windows CPython reports a rendered command line and no executable.
            command = args[1]
            binary = command.split(" -C ", 1)[0].strip('"') if isinstance(command, str) else command[0]
            assert Path(binary).name.lower() in ("git", "git.exe") and "rev-parse" in command
            counts["git"] += 1
        elif event == "sqlite3.connect":
            counts["sqlite_reads" if "?mode=ro" in str(args[0]) else "sqlite_rw"] += 1
        elif event in ("open", "os.scandir", "os.remove", "os.rename", "os.mkdir", "os.rmdir"):
            if isinstance(args[0], int) or not args[0]:
                return
            if not os.path.normcase(os.path.abspath(os.fsdecode(args[0]))).startswith(self.prefix):
                return
            if event == "open":
                write = args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
                counts["writes" if write else "file_reads"] += 1
            else:
                counts["scans" if event == "os.scandir" else "writes"] += 1

    @contextmanager
    def measure(self):
        """Use only around one request at a time in this disposable process."""
        counts = Counter(git=0, file_reads=0, sqlite_reads=0, sqlite_rw=0, writes=0, scans=0,
                         sql_statements=0, sql_reads=0, sql_writes=0, services=0, inventories=0)
        connect = sqlite3.connect

        def trace(sql):
            counts["sql_statements"] += 1
            keyword = sql.split(None, 1)[0].upper()
            if keyword == "SELECT":
                counts["sql_reads"] += 1
            elif keyword in ("INSERT", "UPDATE", "DELETE", "REPLACE", "CREATE", "DROP", "ALTER"):
                counts["sql_writes"] += 1

        def traced(*args, **kwargs):
            connection = connect(*args, **kwargs)
            connection.set_trace_callback(trace)
            return connection

        def counted(key, original):
            @wraps(original)
            def wrapped(*args, **kwargs):
                counts[key] += 1
                return original(*args, **kwargs)
            return wrapped

        with (
            patch.object(sqlite3, "connect", traced),
            patch.object(GovernanceService, "__init__", counted("services", GovernanceService.__init__)),
            patch.object(Windows, "inventory", counted("inventories", Windows.inventory)),
        ):
            assert self.active is None
            self.active = counts
            try:
                yield counts
            finally:
                self.active = None

    async def observe(self, server, host, generation):
        before = host.calls
        with self.measure() as counts:
            start = time.perf_counter_ns()
            response = await server.call_tool("workspace_inventory", {"observe": "auto"})
            elapsed = time.perf_counter_ns() - start
        assert isinstance(response, tuple), "Observation failed"
        content, result = response
        observation = result["observation"]
        assert observation["source"] == "roots" and observation["coverage"] == "unknown"
        assert observation["available"] and not observation["changed"]
        assert not result["suspended"] and len(result["projects"]) == len(host.roots)
        assert result["generation"] == generation
        assert counts["writes"] == counts["scans"] == counts["sqlite_rw"] == counts["sql_writes"] == 0
        assert counts["file_reads"] and counts["sqlite_reads"]
        payload = CallToolResult(content=content, structuredContent=result)
        return {
            "ms": round(elapsed / 1e6, 2), "host_calls": host.calls - before,
            "cached": observation["cached"], "generation_delta": result["generation"] - generation,
            "result_bytes": len(payload.model_dump_json(by_alias=True, exclude_none=True).encode()),
            **counts,
        }


def snapshot(root):
    # Check the disposable fixture outside the measured interval, including SQLite and Git state.
    return {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in root.rglob("*")}


def configure_window(root, paths, capabilities, ecosystem):
    config = root / "operator.toml"
    projects = ""
    if ecosystem:
        projects = "[ecosystems.demo.projects]\n" + "".join(
            f"{p.name}={json.dumps(p.name)}\n" for p in paths
        )
    config.write_text('runtime_dir="runtime"\n'
                      f"[parallel]\nallowed={json.dumps([root.as_posix()], ensure_ascii=False)}\n"
                      f"[mcp]\ncapabilities={json.dumps(capabilities)}\n{projects}", encoding="utf-8")
    # CLI/API overrides precede environment variables. Keep the disposable
    # fixture independent of any AAG_RUNTIME_DIR configured by the operator.
    runtime_dir = root / "runtime"
    if ecosystem:
        registry = Ecosystem("demo", config_file=config, runtime_dir=runtime_dir)
        return dict(window="pilot", ecosystem=registry)
    return dict(window="pilot", workspace=paths[0], config_file=config, runtime_dir=runtime_dir)


def repositories(root, start, size):
    paths = [root / f"repo-{i:02d}" for i in range(start, size)]
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    for path in paths:
        subprocess.run(["git", "init", "-q", "--template=", path], env=env, cwd=root,
                       check=True, timeout=30)
    return paths


def admit(windows, paths):
    # Prepare in bounded batches so the discovery deadline applies independently
    # of runner speed. Both measured observations below cover the entire window.
    for offset in range(0, len(paths), 16):
        batch = paths[offset:offset + 16]
        preview = windows.sync(source="roots", folders=batch, dry_run=True)
        admitted = windows.sync(source="roots", folders=batch, admit=preview["admission_digest"])
        assert all(p["status"] == "ready" for p in admitted["projects"]), "Fixture admission failed"
    return admitted["generation"]


def prepare(root, size, *, capabilities=("parallel",), ecosystem=False):
    """Set up disposable repositories outside all timed or observed requests."""
    root.mkdir()
    paths = repositories(root, 0, size)
    options = configure_window(root, paths, capabilities, ecosystem)
    windows = parallel_runtime(**options).windows
    windows.setup(paths[0])
    generation = admit(windows, paths)
    assert len(windows.selected()["projects"]) == size
    return paths, options, generation


async def exercise(root, size, counters):
    paths, options, generation = prepare(root, size)
    host = Host(paths)
    server = create_server(**options)
    before = snapshot(root)
    with patch.object(server, "get_context", return_value=SimpleNamespace(session=host)):
        first = await counters.observe(server, host, generation)
        repeat = await counters.observe(server, host, generation)
    assert before == snapshot(root)
    assert first["host_calls"] == 1 and not first["cached"]
    assert repeat["host_calls"] == 0 and repeat["cached"]
    assert repeat["git"] <= first["git"] <= size  # No duplicate Git processes per admitted root.
    return {"projects": size, "first": first, "repeat": repeat,
            "host_calls_avoided": first["host_calls"] - repeat["host_calls"]}


async def main():
    with tempfile.TemporaryDirectory(prefix="aag-discovery-") as temporary:
        root = Path(temporary).resolve()
        counters = Counters(root)
        sys.addaudithook(counters.audit)
        for size in (1, 11, 30, 64):
            result = await exercise(root / str(size), size, counters)
            print(json.dumps(result), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
