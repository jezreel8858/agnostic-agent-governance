"""Fresh stdio processes and bounded discovery. Run python -m benchmarks.startup."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import platform
import re
import subprocess
import sys
from contextlib import asynccontextmanager
from importlib.metadata import PathDistribution, version
from pathlib import Path
from tempfile import TemporaryDirectory, gettempdir
from time import perf_counter_ns as clock
from uuid import uuid4

from anyio import BrokenResourceError, ClosedResourceError, EndOfStream
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import McpError
from mcp.types import CONNECTION_CLOSED, ListRootsResult, Root

from benchmarks.experience import source_digest, summarize
from scripts.discovery_check import prepare

LISTS = {
    "list_tools": "tools",
    "list_resources": "resources",
    "list_resource_templates": "resources",
    "list_prompts": "prompts",
}
PROFILE = ("parallel", "operations")


def standalone(entry):
    """Read a disposable launcher's selection. Never execute a separate interpreter."""
    home = entry.parents[1]
    if (entry != home / "bin/aag.exe" or not home.is_relative_to(Path(gettempdir()).resolve())):
        raise ValueError("Use a disposable launcher under the temporary directory")
    selector = home / "state/standalone.json"
    receipt = json.loads(selector.read_bytes())
    active = receipt["active"]
    if receipt["schema"] != 1 or not re.fullmatch(r"[0-9a-f]{32}", active):
        raise ValueError("Invalid selector")
    root = home / "versions" / active
    packages = root / "packages"
    if packages.resolve(strict=True) != packages or not (packages / "aag").is_dir():
        raise ValueError("Invalid packages directory")
    metadata, = packages.glob("mcp-*.dist-info")
    sdk = PathDistribution(metadata).version
    manifest = root / "manifest.json"
    if manifest.is_file():
        python = json.loads(manifest.read_bytes())["python"]
    else:
        # A fixture built by prepare() without Inno only attests the ABI.
        archive, = (root / "python").glob("python3*.zip")
        python = "3." + archive.stem.removeprefix("python3")
    if not all(re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,2}", value) for value in (python, sdk)):
        raise ValueError("Unexpected runtime version")
    return packages, python, sdk


def _grace_outcome(task):
    """The SDK decodes the reply. Retain neither it nor any exception text."""
    try:
        task.result()
    except asyncio.CancelledError:
        return "cancelled"
    except McpError as exc:
        if exc.error.code == -32601:
            return "method_rejected"
        if exc.error.code == CONNECTION_CLOSED:
            return "transport_error"
        if exc.error.code == 0 and exc.error.message == "Request cancelled":
            return "cancelled"
        return "mcp_error"
    except (OSError, EOFError, BrokenResourceError, ClosedResourceError, EndOfStream):
        return "transport_error"
    except Exception:
        return "error"
    return "success"


async def discover(client, capabilities, concurrent, events, *, timeout, grace=0):
    """One attempt per advertised method. Observe late completion only during a bounded grace."""
    async def request(method, capability):
        supported = getattr(capabilities, capability, None) is not None
        event = dict(request=len(events) + 1, method=method, supported=supported,
                     status="unsupported", late=False)
        events.append(event)
        if not supported:
            return
        start = clock()
        task = asyncio.create_task(getattr(client, method)())
        try:
            done, _ = await asyncio.wait([task], timeout=timeout)
            if not done:
                event.update(status="timeout", timeout_ns=clock() - start, grace_outcome="incomplete")
                if grace:
                    done, _ = await asyncio.wait([task], timeout=grace)
                    if done:
                        event["grace_outcome"] = _grace_outcome(task)
                        event["late"] = event["grace_outcome"] == "success"
                return
            try:
                result = task.result()
            except McpError as exc:
                event["status"] = "method_rejected" if exc.error.code == -32601 else "error"
                return
            event["status"] = "success"
            return result
        except asyncio.CancelledError:
            event["cancel_origin"] = "operation" if task.cancelled() else "caller"
            if event["status"] == "timeout":
                event["grace_outcome"] = "interrupted"
            else:
                event["status"] = "cancelled"
            raise
        except Exception:
            event["status"] = "error"
            raise
        finally:
            event["duration_ns"] = clock() - start
            if not task.done():
                task.cancel()
            # Consume even a late exception without extending the grace period
            # for an operation which ignores cancellation.
            task.add_done_callback(lambda t: None if t.cancelled() else t.exception())

    if concurrent:
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(request(*item)) for item in LISTS.items()]
        return tasks[0].result()
    results = [await request(*item) for item in LISTS.items()]
    return results[0]


async def session(params, paths, concurrent, row, timeout):
    events = row["requests"]
    times = row["times"]
    roots = ListRootsResult(roots=[Root(uri=p.as_uri()) for p in paths])

    async def list_roots(_):
        row["host_calls"] += 1
        return roots

    async def request(name, operation, key):
        event = dict(request=len(events) + 1, method=name, operation=key, status="error")
        events.append(event)
        start = clock()
        try:
            reply = await operation
        except asyncio.CancelledError:
            event.update(status="cancelled", cancel_origin="caller")
            raise
        except TimeoutError:
            event["status"] = "timeout"
            raise
        finally:
            times[key] = clock() - start
        if not getattr(reply, "isError", False):
            event["status"] = "success"
        return reply

    async def call(name, arguments, key):
        reply = await request(name, client.call_tool(name, arguments), key)
        if reply.isError or reply.structuredContent is None:
            events[-1]["status"] = "error"
            raise ValueError("Unexpected synthetic tool failure")
        start = clock()
        payload = reply.model_dump_json(by_alias=True, exclude_none=True)
        times[key + "_serialize"] = clock() - start
        row["result_bytes"][key] = len(payload.encode())
        return reply.structuredContent

    @asynccontextmanager
    async def connected():
        closing = None
        row["close_status"] = "not_opened"
        try:
            async with stdio_client(params, errlog=errlog) as streams:
                times["open_ns"] = clock() - start
                row["close_status"] = "incomplete"
                async with ClientSession(*streams, list_roots_callback=list_roots) as connection:
                    try:
                        yield connection
                    finally:
                        closing = clock()
        finally:
            if closing is not None:
                # Includes SDK teardown even when a request raised or was cancelled.
                times["close_ns"] = clock() - closing

    with open(os.devnull, "w") as errlog:
        start = clock()
        async with connected() as client:
            init = await request("initialize", client.initialize(), "initialize_ns")
            before = clock()
            catalog = await discover(client, init.capabilities, concurrent, events,
                                     timeout=timeout, grace=0.25)
            times["discovery_ns"] = clock() - before
            times.update({e["method"] + "_ns": e["duration_ns"] for e in events
                          if "duration_ns" in e})
            if any(e["status"] == "timeout" for e in events):
                row["timeout_scope"] = "discovery"
                raise TimeoutError
            if not catalog or any(e["status"] not in ("success", "unsupported") for e in events):
                raise ValueError("Discovery mismatch")
            names = {tool.name for tool in catalog.tools}
            assert {"workspace_inventory", "pending"} <= names
            result = await call("workspace_inventory", {"observe": "auto"}, "inventory_ns")
            times["until_inventory_ns"] = clock() - start
            assert result["window"] == "pilot" and len(result["projects"]) == len(paths)
            assert not result["suspended"] and not result["observation"]["cached"]
            anchor, = [p for p in result["projects"] if p["alias"] == paths[0].name]
            route = {"work_context": anchor["context"]}
            first = await call("pending", route, "pending_ns")
            times["until_pending_ns"] = clock() - start
            repeated = await call("pending", route, "repeat_pending_ns")
            assert first == repeated
            again = await call("workspace_inventory", {"observe": "auto"}, "repeat_inventory_ns")
            assert again["projects"] == result["projects"]
            row["cached"] = again["observation"]["cached"]
            tools = await request("list_tools", client.list_tools(), "repeat_list_tools_ns")
            assert tools.tools == catalog.tools
        row["close_status"] = "success"


def doctor(command, selection, root):
    # Only an installed interpreter can run doctor's own -I child.
    result = subprocess.run([*command, *selection, "doctor", "--probe", "--mcp"], cwd=root,
                            capture_output=True, timeout=120)
    report = json.loads(result.stdout)
    transport, = [i for i in report["items"] if i["component"] == "transport"]
    return {"status": transport["status"], **{
        k: v for k, v in transport["evidence"].items() if k.endswith("_ns") and type(v) is int
    }}


async def _timed_session(params, paths, concurrent, row, timeout):
    deadline = asyncio.timeout(timeout)
    try:
        async with deadline:
            await session(params, paths, concurrent, row, timeout / 2)
    except* TimeoutError:
        row["status"] = "timeout"
        row.setdefault("timeout_scope", "operation")
    except* Exception:
        row["status"] = "failure"
    finally:
        if deadline.expired():
            row.update(status="timeout", timeout_scope="session")
            for event in row["requests"]:
                if event.get("cancel_origin") == "caller":
                    event["cancel_origin"] = "session_deadline"


async def benchmark(args, root):
    import aag

    source = Path(aag.__file__).resolve().parents[1]
    digest = source_digest(source)
    command = [sys.executable, "-B", "-m", "aag"]
    env = {"PYTHONPATH": str(source)}
    server_python, server_mcp = platform.python_version(), version("mcp")
    if args.mode == "source" and {"site-packages", "dist-packages"}.intersection(source.parts):
        raise ValueError("Run source mode with src on PYTHONPATH")
    if args.mode == "wheel":
        if "site-packages" not in source.parts:
            raise ValueError("Run with the installed wheel outside src")
        command.insert(1, "-I")
        env = {}
    elif args.mode == "standalone":
        entry = args.launcher.resolve(strict=True)
        source, server_python, server_mcp = standalone(entry)
        digest = source_digest(source)
        command, env = [str(entry)], {}
    start = clock()
    paths, options, _ = prepare(root / "fixture", args.projects, capabilities=PROFILE)
    selection = ["--config", str(options["config_file"]), "--workspace", str(paths[0])]
    params = StdioServerParameters(command=command[0], cwd=str(root), env=env,
                                   args=[*command[1:], *selection, "mcp", "--window", "pilot"])
    report = dict(run=uuid4().hex, revision=args.revision, python_source_sha256=digest,
                  platform=platform.platform(), client_python=platform.python_version(),
                  server_python=server_python, server_mcp=server_mcp,
                  client_mcp=version("mcp"), mode=args.mode, transport="official-sdk-stdio",
                  projects=len(paths), capabilities=PROFILE, samples=args.samples,
                  warmup=args.warmup, fixture_ns=clock() - start, ide="unverified",
                  runs=[], summary={})
    if args.mode != "source":
        report["doctor_synthetic"] = doctor(command, selection, root)
    if args.mode != "standalone":
        from benchmarks.startup_phases import measure
        report["instrumented"] = measure(command[:-2], env, root, paths[0], options["config_file"])
    for index in range(args.warmup + args.samples):
        for concurrent in (False, True):
            row = dict(process=uuid4().hex, connection=uuid4().hex, concurrent=concurrent,
                       warmup=index < args.warmup, requests=[], times={}, host_calls=0,
                       result_bytes={}, status="success")
            report["runs"].append(row)
            await _timed_session(params, paths, concurrent, row, args.timeout)
    if args.mode == "standalone" and standalone(entry) != (source, server_python, server_mcp):
        raise RuntimeError("Standalone selection changed during measurement")
    if source_digest(source) != digest:
        raise RuntimeError("Implementation changed during measurement")
    for key in (False, True):
        valid = [r for r in report["runs"] if r["concurrent"] == key
                 and not r["warmup"] and r["status"] == "success"]
        samples = [{name.removesuffix("_ns") + "_ms": ns / 1e6 for name, ns in r["times"].items()}
                   for r in valid]
        report["summary"]["concurrent" if key else "sequential"] = {
            "valid": len(valid), "failed": args.samples - len(valid),
            "times": summarize(samples) if samples else {},
        }
    return report


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "Invalid benchmark arguments. See --help.\n")


def main():
    parser = _Parser(description=__doc__, prog="benchmarks.startup")
    parser.add_argument("--mode", choices=["source", "wheel", "standalone"], default="source")
    parser.add_argument("--launcher", type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--warmup", type=int, default=1)
    parser.add_argument("--projects", type=int, choices=[1, 11, 30, 64], default=11)
    parser.add_argument("--timeout", type=int, default=90)
    args = parser.parse_args()
    if not __debug__ or not re.fullmatch(r"[0-9a-f]{40}|working-tree", args.revision):
        parser.error("Use a full SHA or working-tree, without -O")
    if args.samples < 1 or args.warmup < 0 or args.timeout < 1:
        parser.error("Expected positive sample count and timeout, non-negative warmup")
    if (args.mode == "standalone") != bool(args.launcher):
        parser.error("Pass --launcher only for standalone mode")
    # Keep ambient operator paths out of fixtures, doctor and phase subprocesses.
    paths = {key: os.environ.pop(key, None) for key in ("AAG_RUNTIME_DIR", "AAG_CONFIG_FILE")}
    previous = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        with TemporaryDirectory(prefix="aag26-") as tmp:
            report = asyncio.run(benchmark(args, Path(tmp).resolve()))
    except (Exception, KeyboardInterrupt) as failure:
        status = "cancelled" if isinstance(failure, KeyboardInterrupt) else "failure"
        print(json.dumps({"status": status, "mode": args.mode, "revision": args.revision}))
        raise SystemExit(1) from None
    finally:
        logging.disable(previous)
        os.environ.update({key: value for key, value in paths.items() if value is not None})
    print(json.dumps(report, indent=2))
    if any(r["status"] != "success" for r in report["runs"]) or (
        report.get("doctor_synthetic", {}).get("status") == "failed"
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
