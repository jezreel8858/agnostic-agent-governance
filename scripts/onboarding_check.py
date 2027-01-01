"""End-to-end consumer proof using an installed CLI with MCP, Git and no IDE account."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SCOPE = """
import asyncio, sys
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.types import ListRootsResult, Root

async def main():
    entry, config, a, b = sys.argv[1:]
    calls = root_queries = 0

    async def unselected(_):
        nonlocal root_queries
        root_queries += 1
        return ListRootsResult(roots=[Root(uri=Path(b).as_uri())])

    async def request(operation, *args):
        nonlocal calls
        calls += 1
        return await operation(*args)

    async def open_window(anchor, window, foreign=None):
        params = StdioServerParameters(command=entry, args=[
            "--workspace", anchor, "--config", config, "mcp", "--window", window])
        async with stdio_client(params) as (reader, writer), ClientSession(
            reader, writer, list_roots_callback=unselected if foreign else None,
        ) as client:
            await request(client.initialize)
            tools = (await request(client.list_tools)).tools
            schema = next(t.inputSchema for t in tools if t.name == "workspace_inventory")
            assert "observe" in schema["properties"]
            result = await request(client.call_tool, "workspace_inventory", {})
            assert not result.isError
            current = result.structuredContent
            rows = current["projects"]
            assert not current["suspended"]
            listing = await request(client.call_tool, "work_context",
                                    {"request": {"schema_version": "1", "action": "list"}})
            assert not listing.isError
            if not foreign:
                assert len(rows) == 1
                return rows[0]["project_ref"]
            assert len(rows) == 11 and foreign not in {p["project_ref"] for p in rows}
            for mode in ("auto", "force"):
                args = {"observe": mode}
                if mode == "force":
                    args["target"] = b
                reply = await request(client.call_tool, "workspace_inventory", args)
                assert not reply.isError
                data = dict(reply.structuredContent)
                observation = data.pop("observation")
                assert data == current and observation["source"] == "inventory"
                assert observation["available"] and not observation["changed"]
                assert foreign not in str(observation) and Path(b).name not in str(observation)
                if mode == "force":
                    assert observation["target"]["status"] == "outside_policy"
                    assert observation["operator_required"]
            restricted = await request(client.call_tool, "workspace_roots", {})
            assert restricted.isError and restricted.structuredContent["error"]["code"] == "inventory_restricted"
            assert root_queries == 0
            for row in rows:
                reply = await request(client.call_tool, "plan_list", {"work_context": row["context"]})
                assert not reply.isError, reply
            outside = dict(rows[0]["context"], project_ref=foreign)
            refused = await request(client.call_tool, "plan_list", {"work_context": outside})
            assert refused.isError and refused.structuredContent["error"]["code"] == "project_not_in_window"
            assert (await request(client.call_tool, "workspace_inventory", {})).structuredContent == current
    await open_window(a, "first", await open_window(b, "second"))
    print(calls)
asyncio.run(main())
"""


def exercise(entry, root):
    # Windows validates the public launcher itself. POSIX requires its physical target.
    entry = entry.absolute() if os.name == "nt" else entry.resolve(strict=True)
    root.mkdir()
    user = root / "shared user"
    user.mkdir()
    home = root / "AAG portátil"
    projects = [root / f"repo-{i:02d}" for i in range(12)]
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("AAG_", "GIT_", "PYTHON"))}
    env.update(PYTHONDONTWRITEBYTECODE="1", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    for path in projects:
        subprocess.run(["git", "init", "-q", str(path)], env=env, cwd=root, check=True, timeout=30)
    personal = user / ".copilot/skills/independent/SKILL.md"
    personal.parent.mkdir(parents=True)
    personal.write_bytes(b"Independent")
    mcp = user / "mcp.json"
    guide = user / "global-copilot-instructions.md"
    policy = b"\xef\xbb\xbf# Internal guidelines\r\nKeep this section.\r\n"
    guide.write_bytes(policy)
    previous = b'{"servers":{"existing":{"command":"other","env":{"KEY":"private-canary"}}}}'
    mcp.write_bytes(previous)
    flags = ["--host", "copilot-jetbrains", "--mcp-file", mcp, "--instructions-file", guide,
             "--home", home, "--user-home", user, "--window", "first"]
    selection = [item for path in projects[:11] for item in ("--root", path)]
    calls = 0
    metrics = []

    def run(action, *args, second=False):
        nonlocal calls
        options = (["--host", "copilot-vscode", "--mcp-surface", "copilot-global",
                    "--home", home, "--user-home", user,
                    "--window", "second", "--profile", "second"] if second else flags)
        cmd = [entry, "--workspace", projects[11 if second else 0], "onboard", action, *options, *args]
        if action in {"inspect", "plan", "apply", "verify"}:
            cmd.extend(("--executable", entry))
        start = time.perf_counter_ns()
        process = subprocess.run(list(map(str, cmd)), cwd=root, env=env, capture_output=True, timeout=240)
        elapsed = time.perf_counter_ns() - start
        if b"private-canary" in process.stdout + process.stderr:
            raise RuntimeError(f"onboarding {action} disclosed a sentinel")
        if process.returncode:
            try:
                code = json.loads(process.stderr)["error"]["code"]
            except (KeyError, TypeError, ValueError):
                code = None
            safe = code if code in ("onboarding_changed", "onboarding_blocked", "discovery_limit",
                                    "discovery_timeout", "inventory_conflict") else "validation_failed"
            raise RuntimeError(f"onboarding {action} {safe} (exit {process.returncode})")
        result = json.loads(process.stdout)
        metrics.append({"action": action, "ms": elapsed // 1_000_000, "bytes": len(process.stdout),
                        "files_read": result.get("files_read"),
                        "changed": len(result.get("changed", []))})
        calls += result.get("evidence", {}).get("calls", 0)
        return result

    def apply(plan, *args, second=False):
        return run("apply", "--authorize", "--plan-digest", plan["plan_digest"], *args, second=second)

    inspection = run("inspect", *selection)
    plan = run("plan", *selection)
    assert inspection["environment"] == plan["environment"]
    command = plan["environment"]["executable"]
    assert Path(command).samefile(entry)
    server = json.loads(plan["mcp_proposal"])["servers"]["aag"]
    assert server["command"] == command and server["args"][0] == "--workspace"
    assert not home.exists() and all(not (p / ".aag").exists() for p in projects)
    assert len(plan["projects"]) == 11 and plan["admission_required"] and plan["admission_digest"]
    initial = apply(plan, *selection, "--admit")
    assert initial["status"] == "applied" and not (projects[-1] / ".aag").exists()
    assert guide.read_bytes().startswith(policy)
    assert set(json.loads(mcp.read_bytes())["servers"]) == {"aag", "existing"}
    assert personal.read_bytes() == b"Independent"
    assert all((personal.parents[1] / name / "SKILL.md").is_file() for name in plan["skills"].values())
    verification = run("verify", *selection, "--probe")
    assert verification["mcp_check"]["status"] == "match"
    evidence = verification["evidence"]
    assert evidence["transport"] == "verified" and evidence["new_chat"] == "not_verified"
    assert evidence["client_discovery"] == "not_verified" and len(evidence["native_skills"]) == 5
    assert all(b"private-canary" not in path.read_bytes()
               for path in (home / "runtime/state/onboarding/runs").rglob("*") if path.is_file())
    repeat = run("plan", *selection)
    assert repeat["environment"]["executable"] == command
    assert not repeat["admission_required"] and repeat["changes"] == [] and len(repeat["projects"]) == 11
    assert apply(repeat, *selection)["status"] == "unchanged"
    ref = next(personal.parents[1].rglob("plan-contract.md"))
    content = ref.read_bytes()
    ref.unlink()
    repair = run("plan")
    assert len(repair["changes"]) == 1 and apply(repair)["changed"] == [str(ref)]
    assert ref.read_bytes() == content
    second = run("plan", second=True)
    assert len(second["projects"]) == 1
    other = apply(second, "--admit", second=True)
    assert run("verify", "--probe", second=True)["evidence"]["transport"] == "verified"
    assert run("verify", "--probe")["evidence"]["transport"] == "verified"
    python = Path(plan["environment"]["interpreter"])
    calls += int(subprocess.check_output(
        [python, "-I", "-B", "-c", SCOPE, entry, home / "config/config.toml", projects[0], projects[-1]],
        cwd=root, env=env, timeout=240,
    ))
    for project in projects:
        untracked = subprocess.check_output(["git", "-C", project, "ls-files", "--others"], env=env)
        assert set(untracked.splitlines()) <= {b".aag/project.yaml", b".aag/workspace.yaml"}
        assert not list(project.rglob("receipt.json"))
    run("rollback", "--run-id", other["run_id"], "--authorize", second=True)
    # The second profile uses the same installation. Rolling it back preserves the first.
    assert not (user / ".copilot/mcp-config.json").exists()
    assert personal.exists() and guide.read_bytes().startswith(policy)
    assert len(list(home.rglob("runs.sqlite3"))) == 12
    assert run("plan")["changes"] == []
    print(json.dumps({"operations": len(metrics), "mcp_calls": calls, "metrics": metrics}))



if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--executable", type=Path)
    source.add_argument("--evidence", type=Path, help="Check a local sanitized MAI trace without starting AAG")
    parser.add_argument("--details", action="store_true", help="Include local coverage and first-read counts")
    options = parser.parse_args()
    if options.evidence:
        if __package__:
            from .onboarding_evidence import review_evidence
        else:
            # Isolated Python omits the script directory from the import path.
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            from onboarding_evidence import review_evidence

        try:
            report = review_evidence(json.loads(options.evidence.read_text(encoding="utf-8-sig")))
        except (OSError, ValueError, RecursionError):
            print(json.dumps([dict(scenario="MAI-00", stage="round", status="NOT_VERIFIED",
                                   reason="invalid_evidence", called="unknown")]))
            raise SystemExit(2) from None
        print(json.dumps(report if options.details else report["exceptions"]))
        raise SystemExit(int(bool(report["exceptions"])))
    with tempfile.TemporaryDirectory(prefix="aag-consumer-") as temporary:
        exercise(options.executable, Path(temporary).resolve() / "fixture")
