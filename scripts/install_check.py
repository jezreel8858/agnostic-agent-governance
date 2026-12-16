"""Offline wheel lifecycle test. Run from CI or against an operator-prepared wheelhouse."""

import argparse
import base64
import csv
import hashlib
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


def _release(wheel: Path, work: Path, *, relocated: bool = False) -> Path:
    """Produce a distinct disposable release without a build backend or the checkout."""
    package, version, tags = wheel.name.split("-", 2)
    revision = version.split("+")[0] + ("+relocated" if relocated else "+candidate")
    output = work / f"{package}-{revision}-{tags}"
    original = f"{package}-{version}.dist-info/"
    target = f"{package}-{revision}.dist-info/"
    records = io.StringIO()
    writer = csv.writer(records)
    with ZipFile(wheel) as source, ZipFile(output, "w", ZIP_DEFLATED) as destination:
        for name in source.namelist():
            if name == original + "RECORD":
                continue
            data = source.read(name)
            if name == original + "METADATA":
                data = data.replace(f"Version: {version}".encode(), f"Version: {revision}".encode(), 1)
            if relocated and name == original + "entry_points.txt":
                data = data.replace(b"aag.interfaces.cli:main", b"aag.interfaces.relocated:main")
            if name == "aag/interfaces/cli.py":
                if relocated:
                    name = "aag/interfaces/relocated.py"
                else:
                    # Fail only in the operator's stable environment, after activation.
                    data += (b"\nif Path(sys.prefix).name == 'entry' and "
                             b"(Path(sys.prefix).parent / 'reject-entry').exists():\n"
                             b"    raise SystemExit(47)\n")
            name = name.replace(original, target, 1)
            destination.writestr(name, data)
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
            writer.writerow([name, f"sha256={digest}", len(data)])
        writer.writerow([target + "RECORD", "", ""])
        destination.writestr(target + "RECORD", records.getvalue())
    return output


def exercise(args, work: Path) -> None:
    work = work.resolve(strict=True)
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
    site = Path("Lib") if os.name == "nt" else Path(f"lib/python{sys.version_info.major}.{sys.version_info.minor}")
    site /= "site-packages"
    pointer = home / "entry" / site / "aag.pth"
    if not args.with_mcp:
        incompatible = _release(args.wheel, work, relocated=True)
        original = pointer.read_bytes()
        run(entry, "upgrade", "--from", incompatible, "--wheelhouse", args.wheelhouse,
            error="incompatible_installation")
        assert pointer.read_bytes() == original
        assert run(entry, "--version")["version"] == first["version"]

    release = _release(args.wheel, work)
    updated = run(entry, "upgrade", "--from", release, "--wheelhouse", args.wheelhouse)
    assert updated["previous"] == first and updated["active"]["id"] != first["id"]
    second = updated["active"]
    assert second["version"] != first["version"] and second["mcp"] == first["mcp"]
    assert run(entry, "--version")["version"] == second["version"]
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
    # The active CLI is missing. A separate trusted executable must still be able
    # to roll back without importing or launching the broken release.
    trusted = home / "versions" / first["id"] / interpreter.relative_to(home / "entry")
    active_cli = home / "versions" / second["id"] / site / "aag" / "interfaces" / "cli.py"
    missing = active_cli.with_suffix(".unavailable")
    active_cli.rename(missing)
    try:
        assert subprocess.run([entry, "--version"], env=env, cwd=work,
                              capture_output=True, timeout=60).returncode != 0
        recovered = run(trusted, "-I", "-m", "aag", "--config", config, "rollback", "--home", home)
        assert recovered["active"] == first and recovered["previous"] == second
    finally:
        missing.rename(active_cli)
    assert run(entry, "--version")["version"] == first["version"]
    # The isolated version still starts but fails after the stable pointer changes.
    original = pointer.read_bytes()
    (home / "reject-entry").touch()
    run(entry, "rollback", error="installation_failed")
    assert pointer.read_bytes() == original
    checked = run(entry, "upgrade", "--check")
    assert checked["active"] == first and checked["previous"] == second
    assert compatible == database.read_bytes() and before == config.read_bytes()
    print("Offline install, repeat, probe, self-test, distinct release, recovery and restoration passed.")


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
