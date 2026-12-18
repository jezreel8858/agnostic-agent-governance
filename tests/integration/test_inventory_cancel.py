"""Exercise real SDK cancellation and EOF, with Git outside the admitted projects."""

import asyncio
import os
import shlex
import shutil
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
root = Path(sys.argv[2])
if sys.argv[1] == 'child':
    # Report readiness only after the wrapper exited, with stdout still inherited.
    leader = int(sys.argv[3])
    if os.name == 'nt':
        import _winapi
        handle = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, leader)
        assert _winapi.WaitForSingleObject(handle, 5000) == 0
        _winapi.CloseHandle(handle)
    else:
        deadline = time.monotonic() + 5
        while os.getppid() == leader:
            assert time.monotonic() < deadline
            time.sleep(.01)
    code = 0
else:
    code = subprocess.run([os.environ['FIXTURE_GIT'], *sys.argv[1:]], timeout=10).returncode
    target = os.environ.get('FIXTURE_TREE')
    if not (base / 'hold').exists() or (target and root != Path(target)):
        sys.exit(code)
    if (base / 'orphan').exists() and not (base / 'release').exists():
        leader = os.environ.get('FIXTURE_LEADER', str(os.getpid()))
        subprocess.Popen([sys.executable, '-I', '-S', '-B', __file__, 'child', str(root), str(leader)])
        sys.exit(code)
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
sys.exit(code)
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
        string forwarded = String.Join(" ", Array.ConvertAll(args, arg => "\"" + arg + "\""));
        var start = new ProcessStartInfo(Environment.GetEnvironmentVariable("FIXTURE_PYTHON"),
            "-I -S -B \"" + probe + "\" " + forwarded) { UseShellExecute = false };
        start.EnvironmentVariables["FIXTURE_LEADER"] = Process.GetCurrentProcess().Id.ToString();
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
                       f'{shlex.quote(str(probe))} "$@"\n', encoding="utf-8")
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


def _worktree_read(folder, tool):
    from test_parallel_scenario import binding, create, participant, request, setup
    from test_plans import plan

    runtime, refs, config = setup(folder)
    if tool == "consultation_verify":
        from knowledge_fixture import make_sync_fixture
        from test_consultations import ProviderFixture, write_config
        from test_mcp_catalog import configure

        from aag.application.service import Ecosystem

        sources = make_sync_fixture(folder)
        configure(config, ["collaboration", "knowledge", "parallel", "ecosystem"])
        knowledge = folder / "knowledge.toml"
        write_config(knowledge, sources["config"])
        with config.open("a", encoding="utf-8") as stream:
            stream.write("\n" + knowledge.read_text(encoding="utf-8"))
        runtime = Ecosystem("demo", config_file=config).parallel("idea")

    tree, = create(runtime, "cancel", refs["A"])
    owner = runtime.request(participant(tree, "editor"))["session_ref"]
    context = runtime.request(request("claim", **binding(tree), session_ref=owner, generation=0))["context"]
    service = runtime.route(context)
    if tool == "work_context":
        service.register_plan(plan())
        inputs = {"request": request("handoff", **binding(tree), plan_id="answer")}
    else:
        # Only the original answer is synthetic. The stdio process verifies the
        # proposed span against local artifacts and the actual stored run.
        provider = ProviderFixture()
        run = service.prepare_consultation({
            "schema_version": "1", "request_id": "query-1", "task_id": "fix-orders",
            "connection_id": "notes", "project_ids": ["orders", "consumer"],
            "target_revisions": sources["targets"], "question": "What does the handler return?",
        })["run"]
        service.approve(run["run_id"], run["request_digest"])
        with patch("aag.adapters.knowledge.notebooklm.NotebookLMClient.query", provider.query):
            service.execute_consultation(run["run_id"])
        inputs = {"project_ref": refs["A"], "work_context": context, "run_id": run["run_id"],
                  "proposals": {"schema_version": "1", "citations": provider.citations}}
    return config, tree["path"], inputs


async def exercise(root, count, notify, *, launcher=None, tool="workspace_inventory"):
    import mcp
    from mcp import ClientSession, StdioServerParameters, types
    from mcp.client import stdio
    from mcp.shared.exceptions import McpError

    import aag
    from scripts.discovery_check import prepare

    projects = root / "projects"
    env = dict(PATH=str(root) + os.pathsep + os.environ["PATH"], FIXTURE_PYTHON=sys.executable,
               FIXTURE_GIT=shutil.which("git"))
    inventory = tool == "workspace_inventory"
    if inventory:
        paths, options, _ = prepare(projects, count)
        args = ["--config", str(options["config_file"]), "--workspace", str(paths[0]), "mcp",
                "--window", "pilot"]
        inputs = {"observe": "auto"}
        workers = 4
    else:
        projects.mkdir()
        config, env["FIXTURE_TREE"], inputs = _worktree_read(projects, tool)
        args = ["--config", str(config), "--ecosystem", "demo", "mcp", "--window", "idea"]
        paths = []
        workers = 1
    _git_fixture(root)
    if not notify or not inventory:
        (root / "orphan").touch()
    if launcher is None:
        args = ["-B", "-m", "aag", *args]
        env["PYTHONPATH"] = os.pathsep.join(str(Path(m.__file__).resolve().parents[1]) for m in (aag, mcp))
    params = StdioServerParameters(command=str(launcher or sys.executable), args=args,
                                   env=env, cwd=projects)
    request_ids = []
    cancellations = []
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
                elif getattr(item, "method", None) == "notifications/cancelled":
                    cancellations.append(item.params["requestId"])
                await send(message)

            with patch.object(write, "send", capture):
                async with ClientSession(read, write, list_roots_callback=folders) as client:
                    await client.initialize()
                    assert (await client.list_tools()).tools
                    yield client

    def valid(result):
        assert not result.isError, result.content
        data = result.structuredContent
        if inventory:
            assert not data["suspended"] and len(data["projects"]) == count
        elif tool == "work_context":
            assert data["status"] == "created" and data["handoff"]["plan_id"] == "answer"
        else:
            citation, = data["result"]["citations"]
            assert citation["verification"]["status"] == "verified_coordinates"

    async def fresh(client):
        result = await client.call_tool(tool, inputs)
        valid(result)
        if inventory:
            assert not result.structuredContent["observation"]["cached"]

    def started():
        return [p for p in root.glob("*.lock") if p.stat().st_size]

    tasks = []
    try:
        async with asyncio.timeout(120):
            with patch.object(stdio, "_terminate_process_tree", wraps=stdio._terminate_process_tree) as forced:
                async with connect() as client:
                    if not inventory:
                        await fresh(client)
                        request_ids.clear()
                    (root / "hold").touch()
                    read = asyncio.create_task(client.call_tool(tool, inputs))
                    tasks.append(read)
                    await _until(lambda: read.done() or len(started()) == workers, 15)
                    active = started()
                    assert len(active) == workers and all(map(_locked, active))
                    request_id, = request_ids
                    if notify:
                        # Another request on this connection owns a distinct Git.
                        other = asyncio.create_task(client.call_tool(tool, {} if inventory else inputs))
                        tasks.append(other)
                        await _until(lambda: len(started()) == workers + 1, 10)
                        independent, = set(started()) - set(active)
                        assert _locked(independent)
                        await client.send_notification(types.ClientNotification(
                            types.CancelledNotification(params=types.CancelledNotificationParams(
                                requestId=request_id))))
                        with pytest.raises(McpError) as cancelled:
                            await asyncio.wait_for(read, 5)
                        assert cancelled.value.error.code == 0
                        await _until(lambda: not any(map(_locked, active)), 2)
                        assert _locked(independent)
                        (root / "release").touch()
                        valid(await other)
                        if inventory:
                            await fresh(client)  # serializes behind any cancelled cache writer
                            assert len(list(root.glob("repo-*.*"))) == workers + count * 2
                    else:
                        # Only abandon the local waiter. ClientSession sends no notification.
                        read.cancel()
                        await asyncio.gather(read, return_exceptions=True)
                forced.assert_not_called()
                assert cancellations == ([request_id] if notify else [])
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


@pytest.mark.parametrize("tool", ["work_context", "consultation_verify"])
@pytest.mark.parametrize("notify", [True, False], ids=["cancel", "eof"])
def test_linked_read_cancellation_and_eof(tmp_path, tool, notify):
    asyncio.run(exercise(tmp_path.resolve(), 1, notify, tool=tool))
