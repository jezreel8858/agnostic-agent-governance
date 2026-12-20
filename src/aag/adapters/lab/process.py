"""Short-lived, one-at-a-time workers. No credentials are passed to a product probe."""

import hashlib
import json
import os
import platform
import secrets
import shutil
import subprocess
import sys
import time
from importlib import metadata
from pathlib import Path

from aag.adapters.lab.storage import digest
from aag.contracts.distribution import VERSION
from aag.domain.lab import CRITICAL, INSTRUCTIONS, failed_turn, primary_failure

PACKAGES = {
    "copilot": ("github-copilot-sdk", "1.0.35"),
    "codex": ("openai-codex", "0.179.0"),
    "claude": ("claude-agent-sdk", "0.2.200"),
}
AUTH = {
    "copilot": (
        "AAG_LAB_COPILOT_TOKEN",
        "GITHUB_COPILOT_API_TOKEN",
        "COPILOT_API_URL",
        "COPILOT_GITHUB_TOKEN",
        "GH_TOKEN",
        "GITHUB_TOKEN",
        "GH_CONFIG_DIR",
        "COPILOT_HOME",
        "HOME",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
    ),
    "codex": ("CODEX_HOME", "CODEX_API_KEY"),
    "claude": (
        "ANTHROPIC_API_KEY",
        "CLAUDE_CODE_USE_BEDROCK",
        "CLAUDE_CODE_USE_VERTEX",
        "CLAUDE_CODE_USE_FOUNDRY",
    ),
}


def version(name):
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def dependencies():
    return {
        "git": bool(shutil.which("git")),
        "mcp": version("mcp"),
        "python": platform.python_version(),
        "system": platform.system(),
        "version": VERSION,
        "providers": {p: version(name) for p, (name, _) in PACKAGES.items()},
    }


def context(corpus, options):
    package = Path(__file__).resolve().parents[2]
    hasher = hashlib.sha256()
    for file in sorted(package.rglob("*")):
        if file.suffix in (".py", ".json", ".md", ".yaml") and file.is_file():
            hasher.update(file.relative_to(package).as_posix().encode())
            hasher.update(file.read_bytes())
    return dict(
        version=VERSION,
        artifact=hasher.hexdigest(),
        corpus=digest(corpus),
        instructions=digest(INSTRUCTIONS),
        configuration=digest(options),
        environment=digest(
            {k: v for k, v in dependencies().items() if k not in {"version", "providers"}}
        ),
    )


def automation_allowed(provider, args, report):
    limits = report["limits"]
    return (
        provider == "copilot"
        and os.getenv("GITHUB_ACTIONS") == "true"
        and os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch"
        and os.getenv("GITHUB_REF") == "refs/heads/develop"
        and os.getenv("GITHUB_REPOSITORY") == "jezreel8858/agnostic-agent-governance"
        and bool(os.getenv("AAG_LAB_COPILOT_TOKEN"))
        and bool(args.get("account"))
        and args["account"] == os.getenv("AAG_LAB_AUTOMATION")
        and limits["sessions"] <= 1
        and limits["turns"] <= 1
        and limits["seconds"] <= 180
        and limits["credits"] is not None
        and 0 < limits["credits"] <= 1
    )


def environment(root, provider):
    env = {
        k: os.environ[k]
        for k in (
            "PATH",
            "SYSTEMROOT",
            "WINDIR",
            "COMSPEC",
            "PATHEXT",
            "SystemDrive",
            "PROCESSOR_ARCHITECTURE",
            "NUMBER_OF_PROCESSORS",
        )
        if k in os.environ
    }
    env.update(
        dict.fromkeys(
            ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TMP", "TEMP", "TMPDIR"), str(root)
        )
    )
    env.update(
        USERNAME="lab",
        USER="lab",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_TERMINAL_PROMPT="0",
        PYTHONUTF8="1",
        PYTHONDONTWRITEBYTECODE="1",
    )
    for k in AUTH.get(provider, ()):
        if k in os.environ:
            env[k] = os.environ[k]
    if provider == "codex":
        if env.get("CODEX_API_KEY"):
            env["CODEX_HOME"] = str(root / ".codex")
        else:
            env.setdefault("CODEX_HOME", str(Path.home() / ".codex"))
    return env


def worker_result(output, problem=None):
    """Only complete frames count. Preserve observed SDK turns even after a forced stop."""
    checkpoint = None
    for frame in output.splitlines(keepends=True):
        if not frame.endswith(b"\n"):
            break
        data = json.loads(frame)
        if "progress" in data:
            checkpoint = data["progress"]
        elif not problem and ("results" in data or not checkpoint):
            return data
        elif data.get("problem"):
            problem = primary_failure(problem, data["problem"])
    reason = problem or "worker_failed"
    if not checkpoint:
        return {"problem": reason}
    active = checkpoint.pop("active", None)
    if active:
        results = checkpoint["results"]
        position = checkpoint.pop("position", None)
        recovered = failed_turn(
            checkpoint.pop("events"),
            checkpoint.pop("violation", None),
            reason,
            **checkpoint.pop("usage", {}),
        )
        # Each SDK frame contains every earlier turn. Never infer missing order.
        if (
            type(position) is int
            and position == len(results) + 1
            and all(r.get("position") != position for r in results.values())
        ):
            recovered["position"] = position
        results[active] = recovered
    elif reason in CRITICAL | {"cancelled", "interrupted"}:
        # A stop can race the last completed frame, before the worker exits.
        checkpoint["problem"] = reason
        last = next(reversed(checkpoint["results"].values()), None)
        if last and last["verdict"] != "PASS":
            model = last.get("model")
            last.update(failed_turn(last["events"], last["reason"], reason))
            if last["reason"] != "identity_changed":
                last["model"] = model
    return checkpoint


def worker(root, job, seconds, cancelled):
    if cancelled():
        return {"problem": "cancelled"}
    env = environment(root, job["provider"])
    if job["provider"] == "codex":
        home = Path(env["CODEX_HOME"])
        if not home.is_absolute() or any(
            (home / name).exists()
            for name in (
                "config.toml",
                "hooks.json",
                "AGENTS.md",
                "AGENTS.override.md",
                "skills",
                "plugins",
            )
        ):
            return {"problem": "profile_not_isolated"}
    with subprocess.Popen(
        [sys.executable, "-I", "-B", "-m", "aag.interfaces.lab_worker"],
        cwd=root,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=env,
    ) as process:
        start = time.monotonic()
        data = json.dumps(job).encode()
        try:
            while True:
                try:
                    output, _ = process.communicate(data, timeout=0.5)
                    break
                except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
                    data = None
                    if isinstance(exc, KeyboardInterrupt):
                        if job["group"] != "sdk":
                            raise
                        reason = "interrupted"
                    elif cancelled():
                        reason = "cancelled"
                    elif time.monotonic() - start >= seconds:
                        reason = "timeout"
                    else:
                        continue
                    if job["group"] != "sdk":
                        return {"problem": reason}
                    with (root.parent / "stop").open("xb") as signal:
                        signal.write(reason.encode())
                    try:
                        output, _ = process.communicate(timeout=4)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        output, _ = process.communicate(timeout=4)
                    return worker_result(output, reason)
            return worker_result(output, "worker_failed" if process.returncode else None)
        finally:
            if process.poll() is None:
                # Only SDK sessions watch a signal in their disposable sandbox.
                # A product probe may be running inside an already sealed pilot.
                if job["group"] == "sdk":
                    try:
                        (root.parent / "stop").touch(exist_ok=False)
                        process.wait(timeout=4)
                    except (subprocess.TimeoutExpired, OSError):
                        pass
                if process.poll() is None:
                    process.kill()
                    process.wait()


def run(store, identifier, job, seconds):
    folder = store.folder(identifier) / "work"
    store.check_root(identifier)
    target = folder / ("pilot-" + job["host"] if job["group"] == "pilot" else secrets.token_hex(4))
    if job["group"] == "pilot" and target.exists():
        store.verify(identifier)
        return {"probed": True} if (target / "ready").is_file() else {"problem": "pilot_incomplete"}
    target.mkdir(mode=0o700)
    identity = store.start(identifier, target)
    root = target / "lab"
    root.mkdir()
    try:
        if job["provider"] != "product" and job["group"] != "doctor":
            started = time.monotonic()
            setup = worker(
                root,
                {"provider": "product", "group": "sdk_fixture", "ids": job["ids"]},
                min(seconds, 300),
                lambda: store.stop(identifier),
            )
            if "problem" in setup:
                return setup
            seconds -= time.monotonic() - started
            if seconds <= 0:
                return {"problem": "budget_exhausted"}
        if store.stop(identifier):
            return {"problem": "cancelled"}
        result = worker(root, job, seconds, lambda: store.stop(identifier))
        if result.get("probed"):
            (target / "ready").touch(exist_ok=False)
        return result
    finally:
        store.finish(identifier, target, identity, discard=job["provider"] != "product")
