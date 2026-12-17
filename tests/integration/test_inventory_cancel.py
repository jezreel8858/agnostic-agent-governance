"""Exercise real SDK cancellation and EOF, with Git outside the admitted projects."""

import asyncio
import os
import shlex
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

import pytest

pytest.importorskip("mcp")


# Every invocation leaves a separate record, even if a project was checked twice.
# A release file and an independent upper bound also cover failing assertions.
_PROBE = r"""
import os, subprocess, sys, time
from pathlib import Path

base = Path(__file__).parent
root = Path(sys.argv[1])
if (base / 'orphan').exists() and len(sys.argv) == 2:
    subprocess.Popen([sys.executable, '-I', '-S', '-B', __file__, str(root), 'child'])
    sys.exit(0)
marker = base / (root.name + '-' + os.urandom(12).hex() + '.lock')
with marker.open('xb') as stream:
    if os.name == 'posix':
        import fcntl
        fcntl.flock(stream, fcntl.LOCK_EX)
    stream.write(b'1')
    stream.flush()
    end = time.monotonic() + 25
    while not (base / 'release').exists() and time.monotonic() < end:
        time.sleep(.01)
# rev-parse for the synthetic, unborn repositories
print(root)
print(root / '.git')
print(root / '.git')
"""


def _git_fixture(folder):
    probe = folder / "probe.py"
    probe.write_text(_PROBE, encoding="utf-8")
    if os.name == "nt":
        source = folder / "fixture.cs"
        source.write_text(r"""
using System;
using System.Diagnostics;
using System.IO;
class Fixture {
    static void Main(string[] args) {
        string probe = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "probe.py");
        var start = new ProcessStartInfo(Environment.GetEnvironmentVariable("FIXTURE_PYTHON"),
            "-I -S -B \"" + probe + "\" \"" + args[1] + "\"") { UseShellExecute = false };
        using (var child = Process.Start(start)) {
            child.WaitForExit();
            Environment.ExitCode = child.ExitCode;
        }
    }
}
""", encoding="ascii")
        compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        subprocess.run([compiler, "/nologo", "/out:git.exe", source], cwd=folder, check=True, timeout=45)
    else:
        git = folder / "git"
        git.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -I -S -B '
                       f'{shlex.quote(str(probe))} "$2"\n', encoding="utf-8")
        git.chmod(0o700)


def _locked(path):
    try:
        if os.name == "nt":
            # The probe has no delete sharing. Check without removing its record.
            path.rename(path.with_suffix(".done"))
        else:
            import fcntl

            with path.open("rb") as stream:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (BlockingIOError, PermissionError):
        return True
    except FileNotFoundError:
        pass
    return False


async def _until(condition, timeout):
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(.01)


async def exercise(root, count, notify, *, launcher=None):
    import mcp
    from mcp import ClientSession, StdioServerParameters, types
    from mcp.client import stdio
    from mcp.shared.exceptions import McpError

    import aag
    from scripts.discovery_check import prepare

    paths, options, _ = prepare(root / "projects", count)
    _git_fixture(root)
    if not notify:
        (root / "orphan").touch()
    args = ["--config", str(options["config_file"]), "--workspace", str(paths[0]), "mcp",
            "--window", "pilot"]
    env = dict(PATH=str(root) + os.pathsep + os.environ["PATH"], FIXTURE_PYTHON=sys.executable)
    if launcher is None:
        args = ["-B", "-m", "aag", *args]
        env["PYTHONPATH"] = os.pathsep.join(str(Path(m.__file__).resolve().parents[1]) for m in (aag, mcp))
    params = StdioServerParameters(command=str(launcher or sys.executable), args=args,
                                   env=env, cwd=root / "projects")
    request_ids = []
    roots = types.ListRootsResult(roots=[types.Root(uri=p.as_uri()) for p in paths])

    async def folders(_):
        return roots

    @asynccontextmanager
    async def connect():
        async with stdio.stdio_client(params) as (read, write):
            send = write.send

            async def capture(message):
                item = message.message.root
                if getattr(item, "method", None) == "tools/call":
                    request_ids.append(item.id)
                await send(message)

            with patch.object(write, "send", capture):
                async with ClientSession(read, write, list_roots_callback=folders) as client:
                    await client.initialize()
                    assert (await client.list_tools()).tools
                    yield client

    async def fresh(client):
        result = await client.call_tool("workspace_inventory", {"observe": "auto"})
        assert not result.isError and not result.structuredContent["observation"]["cached"]
        assert not result.structuredContent["suspended"]
        assert len(result.structuredContent["projects"]) == count

    def started():
        return [p for p in root.glob("*.lock") if p.stat().st_size]

    tasks = []
    try:
        async with asyncio.timeout(120):
            with patch.object(stdio, "_terminate_process_tree", wraps=stdio._terminate_process_tree) as forced:
                async with connect() as client:
                    read = asyncio.create_task(client.call_tool("workspace_inventory", {"observe": "auto"}))
                    tasks.append(read)
                    await _until(lambda: read.done() or len(started()) == 4, 15)
                    active = started()
                    assert len(active) == 4 and all(map(_locked, active))
                    request_id, = request_ids
                    if notify:
                        # A second, non-observing read on the same connection owns a fifth Git.
                        other = asyncio.create_task(client.call_tool("workspace_inventory", {}))
                        tasks.append(other)
                        await _until(lambda: len(started()) == 5, 10)
                        independent, = set(started()) - set(active)
                        await client.send_notification(types.ClientNotification(
                            types.CancelledNotification(params=types.CancelledNotificationParams(
                                requestId=request_id))))
                        with pytest.raises(McpError) as cancelled:
                            await asyncio.wait_for(read, 5)
                        assert cancelled.value.error.code == 0
                        await _until(lambda: not any(map(_locked, active)), 2)
                        assert _locked(independent)
                        (root / "release").touch()
                        result = await other
                        assert not result.isError and len(result.structuredContent["projects"]) == count
                        await fresh(client)  # serializes behind any cancelled cache writer
                        assert len(list(root.glob("repo-*.*"))) == 4 + count * 2
                    else:
                        # Only abandon the local waiter. ClientSession sends no notification.
                        read.cancel()
                        await asyncio.gather(read, return_exceptions=True)
                forced.assert_not_called()
            await _until(lambda: not any(map(_locked, active)), 2)
            (root / "release").touch()
            async with connect() as restarted:
                await fresh(restarted)
    finally:
        (root / "release").touch()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await _until(lambda: not any(_locked(p) for p in started()), 5)


@pytest.mark.parametrize(("count", "notify"), [(11, True), (4, False)])
def test_inventory_cancellation_and_eof(tmp_path, count, notify):
    asyncio.run(exercise(tmp_path.resolve(), count, notify))
