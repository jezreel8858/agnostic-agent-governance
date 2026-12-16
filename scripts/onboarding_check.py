"""End-to-end consumer proof using an installed CLI with MCP, Git and no IDE account."""

import argparse
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path


def exercise(entry, root):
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
        options = (["--host", "copilot-vscode", "--home", home, "--user-home", user,
                    "--window", "second", "--profile", "second"] if second else flags)
        cmd = [entry, "--workspace", projects[11 if second else 0], "onboard", action, *options, *args]
        start = time.perf_counter_ns()
        process = subprocess.run(list(map(str, cmd)), cwd=root, env=env, capture_output=True, timeout=240)
        elapsed = time.perf_counter_ns() - start
        if process.returncode:
            raise RuntimeError(f"onboarding {action} failed: {process.stderr[-400:]!r} {process.stdout[:480]!r}")
        assert b"private-canary" not in process.stdout
        result = json.loads(process.stdout)
        metrics.append({"action": action, "ms": elapsed // 1_000_000, "bytes": len(process.stdout),
                        "files_read": result.get("files_read"),
                        "changed": len(result.get("changed", []))})
        calls += result.get("evidence", {}).get("calls", 0)
        return result

    def apply(plan, *args, second=False):
        return run("apply", "--authorize", "--plan-digest", plan["plan_digest"], *args, second=second)

    run("inspect", *selection)
    plan = run("plan", *selection)
    assert not home.exists() and all(not (p / ".aag").exists() for p in projects)
    assert len(plan["projects"]) == 11 and plan["admission_required"] and plan["admission_digest"]
    initial = apply(plan, *selection, "--admit")
    assert initial["status"] == "applied" and not (projects[-1] / ".aag").exists()
    assert guide.read_bytes().startswith(policy)
    assert set(json.loads(mcp.read_bytes())["servers"]) == {"aag", "existing"}
    assert personal.read_bytes() == b"Independent"
    assert all((personal.parents[1] / name / "SKILL.md").is_file() for name in plan["skills"].values())
    evidence = run("verify", "--probe")["evidence"]
    assert evidence["transport"] == "verified" and evidence["new_chat"] == "not_verified"
    repeat = run("plan")
    assert not repeat["admission_required"] and repeat["changes"] == [] and len(repeat["projects"]) == 11
    assert apply(repeat)["status"] == "unchanged"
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
    run("rollback", "--run-id", other["run_id"], "--authorize", second=True)
    # The second profile uses the same installation. Rolling it back preserves the first.
    assert not (user / ".copilot/mcp-config.json").exists()
    assert personal.exists() and guide.read_bytes().startswith(policy)
    assert len(list(home.rglob("runs.sqlite3"))) == 12
    assert run("plan")["changes"] == []
    print(json.dumps({"operations": len(metrics), "mcp_calls": calls, "metrics": metrics}))



if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--executable", type=Path, required=True)
    options = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="aag-consumer-") as temporary:
        exercise(options.executable.resolve(strict=True), Path(temporary).resolve() / "fixture")
