"""Offline wheel lifecycle test. Run from CI or against an operator-prepared wheelhouse."""

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path


def exercise(args, work: Path) -> None:
    scripts = work / "bootstrap"
    scripts.mkdir()
    for filename in ("install.py", "install.ps1"):
        shutil.copy2(Path(__file__).with_name(filename), scripts)
    home = work / "AAG ação"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AAG_", "PYTHON", "PIP_"))}
    env.update(PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1",
               AAG_CONFIG_FILE=str(home / "config" / "config.toml"),
               AAG_RUNTIME_DIR=str(home / "runtime"))

    def run(*command, error=None):
        result = subprocess.run(list(map(str, command)), cwd=work, env=env, encoding="utf-8",
                                capture_output=True, timeout=900)
        if error:
            assert result.returncode == 2, (result.stdout, result.stderr)
            assert json.loads(result.stderr)["error"]["code"] == error, result.stderr
        else:
            assert result.returncode == 0, (result.stdout, result.stderr)
            return json.loads(result.stdout)

    if args.powershell:
        command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-File", scripts / "install.ps1",
                   "-Python", sys.executable, "-Home", home, "-Wheel", args.wheel,
                   "-Wheelhouse", args.wheelhouse]
        if args.with_mcp:
            command.append("-WithMcp")
    else:
        command = [sys.executable, "-I", "-B", scripts / "install.py",
                   "--home", home, "--wheel", args.wheel, "--wheelhouse", args.wheelhouse]
        if args.with_mcp:
            command.append("--with-mcp")
    result = run(*command)
    assert result["changed"] and result["active"]["mcp"] == args.with_mcp
    entry = Path(result["executable"])
    first = result["active"]
    config = Path(result["config"])
    config.write_bytes(config.read_bytes() + b"# preserved\n")
    before = config.read_bytes()
    assert run(entry, "--version")["version"] == first["version"]
    interpreter = entry.with_name("python.exe" if os.name == "nt" else "python")
    profile = run(interpreter, "-I", "-B", "-c",
                  "from importlib.util import find_spec; import json; "
                  "print(json.dumps([find_spec(n) is not None for n in ['pytest','ruff','mcp']]))")
    assert profile == [False, False, args.with_mcp], profile
    assert not run(*command)["changed"]
    assert run(entry, "setup", "--home", home, "--check")["status"] == "passed"
    assert run(entry, "--config", config, "doctor", "--probe")["probe"]["status"] == "passed"
    assert run(entry, "self-test", "--offline")["status"] == "passed"
    if args.smoke:
        print("Isolated offline install, repeat, probe and self-test passed.")
        return
    # An explicit home must still match the Python doing the upgrade.
    run(interpreter, "-I", "-c",
        "import sysconfig; sysconfig.get_platform = lambda: 'incompatible'; "
        "from aag.interfaces.cli import main; raise SystemExit(main())",
        "upgrade", "--check", "--home", home, error="incompatible_installation")
    hidden = entry.with_suffix(".unavailable")
    entry.rename(hidden)
    try:
        run(interpreter, "-I", "-m", "aag", "upgrade", "--check", "--home", home,
            error="incompatible_installation")
    finally:
        hidden.rename(entry)
    run(entry, "rollback", error="rollback_unavailable")
    empty = work / "empty"
    empty.mkdir()
    run(entry, "upgrade", "--from", args.wheel, "--wheelhouse", empty, error="installation_failed")
    assert run(entry, "upgrade", "--check")["active"] == first
    updated = run(entry, "upgrade", "--from", args.wheel, "--wheelhouse", args.wheelhouse)
    assert updated["previous"] == first and updated["active"]["id"] != first["id"]
    database = home / "runtime" / "state" / "workspaces" / "synthetic" / "runs.sqlite3"
    database.parent.mkdir(parents=True)
    with closing(sqlite3.connect(database)) as conn:
        conn.execute("PRAGMA user_version = 5")
    newer = database.read_bytes()
    run(entry, "rollback", error="incompatible_state")
    assert newer == database.read_bytes()
    with closing(sqlite3.connect(database)) as conn:
        conn.execute("PRAGMA user_version = 4")
    compatible = database.read_bytes()
    assert run(entry, "rollback")["active"] == first
    assert run(entry, "upgrade", "--check")["active"] == first
    assert compatible == database.read_bytes() and before == config.read_bytes()
    print("Offline install, repeat, probe, self-test, failed upgrade, upgrade and rollback passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--wheelhouse", type=Path, required=True)
    parser.add_argument("--with-mcp", action="store_true")
    parser.add_argument("--powershell", action="store_true")
    parser.add_argument("--smoke", action="store_true")
    options = parser.parse_args()
    options.wheel = options.wheel.resolve(strict=True)
    options.wheelhouse = options.wheelhouse.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="aag-") as directory:
        exercise(options, Path(directory))
