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

from aag.adapters.lab.private import Receiver
from aag.adapters.lab.storage import digest, fingerprint
from aag.adapters.storage.paths import direct, private_path
from aag.contracts.distribution import VERSION
from aag.domain.errors import GovernanceError
from aag.domain.lab import (
    INSTRUCTIONS,
    STOP_REASONS,
    failed_turn,
    primary_failure,
    shutdown_failure,
)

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
        if "CODEX_API_KEY" in env:
            env.pop("CODEX_HOME", None)
        else:
            env.setdefault("CODEX_HOME", str(Path.home() / ".codex"))
    return env


def private_codex_profile(root, seconds=60):
    """Return the private environment and independent physical IDs for worker stdin."""
    private_path(root)
    home, temporary = root / ".codex", root / "tmp"
    if not root.is_dir() or root.name != "lab":
        raise ValueError("profile_preparation_failed")
    identities = {root.parent: fingerprint(root.parent), root: fingerprint(root)}
    for path in (home, temporary):
        if fingerprint(root) != identities[root]:
            raise ValueError("profile_preparation_failed")
        path.mkdir(mode=0o700)
        identities[path] = fingerprint(path)
    for path, identity in identities.items():
        if identity != fingerprint(path) or not path.is_dir() or path.resolve() != path:
            raise ValueError("profile_preparation_failed")
    if any(home.iterdir()) or any(temporary.iterdir()) or home.samefile(temporary):
        raise ValueError("profile_preparation_failed")
    env = {"CODEX_HOME": str(home), **dict.fromkeys(("TEMP", "TMP", "TMPDIR"), str(temporary))}
    return env, {"directories": list(identities.values()), "deadline": time.monotonic() + seconds}


def verify_codex_profile(root, profile):
    paths = (root.parent, root, root / ".codex", root / "tmp")
    if root.name != "lab" or not profile or any(not path.is_dir() for path in paths):
        raise ValueError("profile_preparation_failed")
    if [fingerprint(path) for path in paths] != profile["directories"]:
        raise ValueError("profile_preparation_failed")


def _isolated_profile(home):
    conflicts = (
        "config.toml",
        "hooks.json",
        "AGENTS.md",
        "AGENTS.override.md",
        "skills",
        "plugins",
    )
    try:
        return (
            home.is_absolute()
            and direct(home)
            and home.is_dir()
            and not any(direct(home / name, missing_ok=True) for name in conflicts)
        )
    except (GovernanceError, OSError):
        return False


def worker_result(output, problem=None):
    """Only complete frames count. Preserve observed SDK turns even after a forced stop."""
    checkpoint = None
    requested = problem if problem in {"timeout", "interrupted", "cancelled"} else None
    for frame in output.splitlines(keepends=True):
        if not frame.endswith(b"\n"):
            break
        data = json.loads(frame)
        if "progress" in data:
            checkpoint = data["progress"]
            continue
        if not problem and ("results" in data or not checkpoint):
            return data
        if not checkpoint and "results" not in data:
            data["problem"] = shutdown_failure(data.get("problem"), problem)
            return data
        problem = primary_failure(problem, data.get("problem"))
        if "results" in data:
            checkpoint = data
        elif data.get("close_failed"):
            checkpoint["close_failed"] = True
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
        diagnostic = checkpoint.pop("turn_diagnostic", None)
        if diagnostic:
            recovered["turn_diagnostic"] = diagnostic
        if requested == "timeout":
            checkpoint["problem"] = reason
        # Each SDK frame contains every earlier turn. Never infer missing order.
        if (
            type(position) is int
            and position == len(results) + 1
            and all(r.get("position") != position for r in results.values())
        ):
            recovered["position"] = position
        results[active] = recovered
    else:
        # A completed turn does not attest to successful session shutdown.
        checkpoint["problem"] = reason
        last = next(reversed(checkpoint["results"].values()), None)
        if (
            last
            and last["verdict"] != "PASS"
            and reason in STOP_REASONS
            and not last.get("meaning")
        ):
            model = last.get("model")
            last.update(failed_turn(last["events"], last["reason"], reason))
            if last["reason"] != "identity_changed":
                last["model"] = model
    if requested and checkpoint["results"]:
        last = next(reversed(checkpoint["results"].values()))
        if "turn_diagnostic" in last:
            last["turn_diagnostic"]["supervisor_stop"] = requested
    return checkpoint


def worker(root, job, seconds, cancelled):
    if cancelled():
        return {"problem": "cancelled"}
    try:
        env = environment(root, job["provider"])
        if job["provider"] == "codex" and "CODEX_API_KEY" in env:
            profile, job["private_profile"] = private_codex_profile(root, seconds)
            env.update(profile)
    except (OSError, GovernanceError, ValueError, RuntimeError):
        if job["provider"] != "codex":
            raise
        return {"problem": "profile_preparation_failed"}
    if job["provider"] == "codex" and not _isolated_profile(Path(env["CODEX_HOME"])):
        return {"problem": "profile_not_isolated"}
    with (
        Receiver(job) as channel,
        subprocess.Popen(
            [sys.executable, "-I", "-B", "-m", "aag.interfaces.lab_worker"],
            cwd=root,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            **channel.options,
        ) as process,
    ):
        start = time.monotonic()
        data = json.dumps(channel.attach(process.pid)).encode()
        try:
            while True:
                try:
                    output, _ = process.communicate(data, timeout=0.1 if channel.reader else 0.5)
                    break
                except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
                    data = None
                    channel.drain()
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
                    result = worker_result(output, reason)
                    if (
                        reason == "timeout"
                        and not result.get("results")
                        and result.get("problem") == reason
                    ):
                        # No active frame to carry the origin. A provider-local
                        # TimeoutError alone must not terminate the campaign.
                        result["supervisor_timeout"] = True
                    return result
            return channel.finish(
                worker_result(output, "worker_failed" if process.returncode else None)
            )
        finally:
            if process.poll() is None:
                # Only SDK sessions watch a signal in their disposable sandbox.
                # A product probe may be running inside an already sealed pilot.
                if job["group"] == "sdk":
                    try:
                        with (root.parent / "stop").open("xb") as signal:
                            signal.write(b"cancelled")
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
    job = job.copy()
    lab_identity = None
    result = None
    try:
        try:
            root.mkdir(mode=0o700)
            if job["provider"] == "codex":
                lab_identity = fingerprint(root)
        except OSError:
            if job["provider"] != "codex":
                raise
            result = {"problem": "profile_preparation_failed"}
            return result
        if job["provider"] != "product" and job["group"] != "doctor":
            started = time.monotonic()
            setup = worker(
                root,
                {"provider": "product", "group": "sdk_fixture", "ids": job["ids"]},
                min(seconds, 300),
                lambda: store.stop(identifier),
            )
            if "problem" in setup:
                if setup["problem"] == "timeout":
                    setup["supervisor_timeout"] = True
                result = setup
                return result
            seconds -= time.monotonic() - started
            if seconds <= 0:
                result = {"problem": "budget_exhausted"}
                return result
        if store.stop(identifier):
            result = {"problem": "cancelled"}
            return result
        if lab_identity and (fingerprint(target) != identity or fingerprint(root) != lab_identity):
            result = {"problem": "profile_preparation_failed"}
            return result
        if job.get("review"):
            job["campaign"] = identifier
        result = worker(root, job, seconds, lambda: store.stop(identifier))
        if result.get("probed"):
            (target / "ready").touch(exist_ok=False)
        return result
    finally:
        try:
            if lab_identity and fingerprint(root) != lab_identity:
                raise ValueError("identity_changed")
            if "private_profile" in job:
                verify_codex_profile(root, job["private_profile"])
            store.finish(identifier, target, identity, discard=job["provider"] != "product")
        except (GovernanceError, OSError, ValueError):
            if not result or not (
                result.get("problem") or job["group"] == "sdk" and result.get("results")
            ):
                raise
            result["cleanup_failed"] = True
