"""F11 consumer benchmark. Run python -B -m scripts.discovery_check with the MCP extra.

Measure one FastMCP tool call per observation, excluding startup and fixture creation.
Only the roots provider is synthetic. The separate onboarding check exercises stdio.
"""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from mcp.types import CallToolResult, ListRootsResult, Root

from aag.application.service import parallel_runtime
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
            counts["sqlite_reads" if "?mode=ro" in str(args[0]) else "writes"] += 1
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

    async def observe(self, server, host, generation):
        before = host.calls
        counts = Counter(git=0, file_reads=0, sqlite_reads=0, writes=0, scans=0)
        self.active = counts
        try:
            start = time.perf_counter_ns()
            response = await server.call_tool("workspace_inventory", {"observe": "auto"})
            elapsed = time.perf_counter_ns() - start
        finally:
            self.active = None
        assert isinstance(response, tuple), "Observation failed"
        content, result = response
        observation = result["observation"]
        assert observation["source"] == "roots" and observation["coverage"] == "unknown"
        assert observation["available"] and not observation["changed"]
        assert not result["suspended"] and len(result["projects"]) == len(host.roots)
        assert result["generation"] == generation
        assert counts["writes"] == counts["scans"] == 0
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


async def exercise(root, size, counters):
    root.mkdir()
    paths = [root / f"repo-{i:02d}" for i in range(size)]
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    for path in paths:
        subprocess.run(["git", "init", "-q", "--template=", path], env=env, cwd=root,
                       check=True, timeout=30)
    config = root / "operator.toml"
    config.write_text(f"[parallel]\nallowed={json.dumps([root.as_posix()], ensure_ascii=False)}\n"
                      "[mcp]\ncapabilities=['parallel']\n", encoding="utf-8")
    options = dict(window="pilot", workspace=paths[0], config_file=config, runtime_dir=root / "runtime")
    windows = parallel_runtime(**options).windows
    windows.setup(paths[0])
    # Prepare in bounded batches so the discovery deadline applies independently
    # of runner speed. Both measured observations below cover the entire window.
    for offset in range(0, size, 16):
        batch = paths[offset:offset + 16]
        preview = windows.sync(source="roots", folders=batch, dry_run=True)
        admitted = windows.sync(source="roots", folders=batch, admit=preview["admission_digest"])
        assert all(p["status"] == "ready" for p in admitted["projects"]), "Fixture admission failed"
    assert len(windows.selected()["projects"]) == size
    host = Host(paths)
    server = create_server(**options)
    before = snapshot(root)
    with patch.object(server, "get_context", return_value=SimpleNamespace(session=host)):
        first = await counters.observe(server, host, admitted["generation"])
        repeat = await counters.observe(server, host, admitted["generation"])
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
