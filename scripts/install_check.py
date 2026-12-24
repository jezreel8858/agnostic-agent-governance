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
from contextlib import closing
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from bootstrap_check import clean_python, proof_directory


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
            # A synthetic local version never inherits the release's source claims.
            if name in {original + "RECORD", "aag/contracts/build.json"}:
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


SHELLS = ("cmd", "windows-powershell", "pwsh", "git-bash", "bash", "zsh")


def _bootstrap(args, scripts, home, env, *, interpreter):
    """Keep every path out of shell syntax. Require a witness emitted by the chosen interpreter."""
    python = [
        interpreter,
        "-I",
        "-B",
        scripts / "install.py",
        "--home",
        home,
        "--wheel",
        args.wheel,
        "--wheelhouse",
        args.wheelhouse,
    ]
    if args.with_mcp:
        python.append("--with-mcp")
    if args.powershell:
        python = [
            scripts / "install.ps1",
            "-Python",
            interpreter,
            "-Home",
            home,
            "-Wheel",
            args.wheel,
            "-Wheelhouse",
            args.wheelhouse,
        ]
        if args.with_mcp:
            python.append("-WithMcp")
    return shell_command(python, scripts, env, args.shell, wrapper=args.powershell)


def shell_command(python, scripts, env, shell, *, wrapper=False):
    """Run the exact bootstrap arguments from either a wheelhouse or a verified ZIP."""
    if not shell and not wrapper:
        return python, None
    if wrapper:
        shell = "windows-powershell"
    witness = scripts / "shell.txt"
    env["CHECK_WITNESS"] = str(witness)
    if shell == "cmd":
        # ASCII source, Unicode values in the native Windows environment.
        command = scripts / "exercise.cmd"
        for index, value in enumerate(python):
            env[f"CHECK_ARG_{index}"] = str(value)
        call = " ".join(f'"%CHECK_ARG_{i}%"' for i in range(len(python)))
        command.write_text(
            '@echo off\nif not defined CMDEXTVERSION if "%CMDEXTVERSION%"=="" exit /b 7\n'
            '>"%CHECK_WITNESS%" echo cmd\n' + call + '\nexit /b %ERRORLEVEL%\n', encoding="ascii")
        cmd = Path(os.environ["SystemRoot"]) / "System32" / "cmd.exe"
        env["PATH"] = str(cmd.parent)
        return [cmd, "/d", "/e:on", "/v:off", "/c", "bootstrap\\exercise.cmd"], witness
    if shell in ("windows-powershell", "pwsh"):
        expected = "5.1" if shell == "windows-powershell" else "7"
        executable = "powershell.exe" if shell == "windows-powershell" else "pwsh.exe"
        for index, value in enumerate(python):
            env[f"CHECK_ARG_{index}"] = str(value)
        # Use literal switches for the optional PowerShell script's parameter binder.
        call = " ".join(str(v) if wrapper and str(v).startswith("-") else
                        f"$env:CHECK_ARG_{i}" for i, v in enumerate(python))
        expression = (
            "$ErrorActionPreference='Stop'; "
            f"if ($PSVersionTable.PSVersion.ToString() -notlike '{expected}.*') {{ exit 7 }}; "
            f"[IO.File]::WriteAllText($env:CHECK_WITNESS,'{shell}'); & {call}; exit $LASTEXITCODE"
        )
        return [executable, "-NoProfile", "-NonInteractive", "-Command", expression], witness
    if shell == "git-bash":
        git = shutil.which("git.exe")
        if not git or os.name != "nt":
            raise RuntimeError("Git for Windows is required")
        version = subprocess.check_output([git, "--version"], env=env, text=True, timeout=15).strip()
        if ".windows." not in version:
            raise RuntimeError(f"Expected Git for Windows, got {version}")
        root = Path(git).resolve(strict=True).parents[1]
        executable = root / "bin" / "bash.exe"
        # bin/bash.exe is the launcher. The running Bash must be the one in this
        # Git distribution, regardless of the inherited, user-settable OSTYPE.
        env["CHECK_BASH"] = (root / "usr" / "bin" / "bash.exe").resolve(strict=True).as_posix()
        env["MSYS2_ARG_CONV_EXCL"] = "*"
        env["CHECK_WITNESS"] = witness.as_posix()
        check = '[[ -n "$BASH_VERSION" && "$BASH" -ef "$CHECK_BASH" ]]'
    elif shell == "bash":
        executable, check = "bash", '[[ -n "$BASH_VERSION" && "$OSTYPE" == linux* ]]'
    else:
        executable, check = "zsh", '[[ -n "$ZSH_VERSION" && "$OSTYPE" == darwin* ]]'
    flags = ["-f"] if shell == "zsh" else ["--noprofile", "--norc"]
    env.pop("BASH_ENV", None)
    env.pop("ENV", None)
    expression = (check + f' || {{ echo "Unexpected interpreter for {shell}" >&2; exit 7; }}; '
                  f'printf %s {shell} > "$CHECK_WITNESS" || exit 8; exec "$@"')
    return [executable, *flags, "-c", expression, shell, *python], witness


def exercise_projects(run, entry: Path, work: Path, home: Path, env: dict) -> dict:
    """Exercise independent evidence and approvals through fresh CLI processes."""
    roots = [work / "one", work / "two"]
    config = home / "config" / "config.toml"
    state = home / "runtime" / "state"
    request = work / "request.json"
    request.write_text(json.dumps({
        "schema_version": "1", "request_id": "sample", "effect": "write",
        "capability": "workspace.write", "targets": ["sample.txt"],
        "parameters": {"changes": [{"path": "sample.txt", "content": "after",
                                     "before_sha256": hashlib.sha256(b"before").hexdigest()}]},
    }), encoding="utf-8")
    runs = []
    for root in roots:
        root.mkdir()
        (root / "sample.txt").write_bytes(b"before")
        cli = entry, "--config", config, "--workspace", root
        run(*cli, "init", "--project-id", root.name)
        prepared = run(*cli, "prepare", "--file", request)
        assert prepared["status"] == "pending_approval"
        runs.append((cli, prepared["run_id"], prepared["request_digest"]))
    assert len(list(state.glob("workspaces/*/runs.sqlite3"))) == 2
    for index, (cli, run_id, digest) in enumerate(runs):
        assert run(*cli, "status", run_id)["authorization"] is None
        run(*cli, "approve", run_id, "--digest", digest)
        done = run(*cli, "execute", run_id)
        assert done["status"] == "succeeded"
        persisted = run(*cli, "status", run_id)
        assert persisted["result"] == done["result"] and persisted["authorization"]
        assert (roots[index] / "sample.txt").read_bytes() == b"after"
        if not index:
            assert (roots[1] / "sample.txt").read_bytes() == b"before"
    bundle = home / "bundles" / "codex"
    run(*runs[0][0], "render", "--host", "codex", "--host-version", "synthetic",
        "--executable", entry, "--output", bundle)
    git = shutil.which("git")
    if git:
        root = roots[0]
        previous = env.copy()
        env.update(PATH=os.pathsep.join([str(Path(git).parent), env["PATH"]]),
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        try:
            for command in (["init", "-b", "develop"], ["add", "."], ["commit", "-m", "fixture"]):
                subprocess.run([git, "-c", "user.name=AAG", "-c", "user.email=aag@example.invalid",
                                *command], cwd=root, check=True, capture_output=True, env=env, timeout=30)
            cli = entry, "--config", config
            selection = "--window", "proof"
            run(*cli, "workspace", "setup", *selection, "--anchor", root)
            assert run(*cli, "workspace", "sync", *selection)["projects"]
            create = "work", "create", *selection, "--request-id", "proof", "--reference", "PROOF-1"
            assert run(*cli, *create)["work_id"] == run(*cli, *create)["work_id"]
            assert (state / "coordination.sqlite3").is_file()
        finally:
            env.clear()
            env.update(previous)
    print(f"Two independent workspaces, approvals and evidence passed. Git coordination: {bool(git)}.")
    projection = [p for p in bundle.rglob("*") if p.is_file()]
    assert projection
    files = [config, *(root / ".aag/project.yaml" for root in roots), *projection,
             *state.rglob("*.sqlite3")]
    return {path: path.read_bytes() for path in files}


def exercise(args, work: Path) -> None:
    work = work.resolve(strict=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AAG_", "PYTHON", "PIP_"))}
    with clean_python(work, env) as consumer:
        _exercise(args, work, env, consumer)


def _exercise(args, work, env, consumer):
    scripts = work / "bootstrap"
    scripts.mkdir()
    for filename in ("install.py", "install.ps1"):
        shutil.copy2(Path(__file__).with_name(filename), scripts)
    home = work / "AAG ação"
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
            assert result.returncode == 0, (Path(command[0]).name, result.returncode,
                                            result.stdout, result.stderr)
            return json.loads(result.stdout)

    command, witness = _bootstrap(args, scripts, home, env, interpreter=consumer)

    def install():
        if witness:
            witness.unlink(missing_ok=True)
        result = run(*command)
        if witness:
            name = witness.read_text(encoding="ascii").strip()
            assert name == ("windows-powershell" if args.powershell else args.shell)
            print(f"Verified bootstrap interpreter: {name}")
        return result

    result = install()
    assert result["changed"] and result["active"]["mcp"] == args.with_mcp
    entry = Path(result["executable"])
    first = result["active"]
    assert first["sha256"] == hashlib.sha256(args.wheel.read_bytes()).hexdigest()
    config = Path(result["config"])
    config.write_bytes(config.read_bytes() + b"# preserved\n")
    before = config.read_bytes()
    assert run(entry, "--version")["version"] == first["version"]
    interpreter = entry.with_name("python.exe" if os.name == "nt" else "python")
    profile = run(interpreter, "-I", "-B", "-c",
                  "from importlib.util import find_spec; import json; "
                  "print(json.dumps([find_spec(n) is not None for n in ['pytest','ruff','mcp']]))")
    assert profile == [False, False, args.with_mcp], profile
    repeated = install()
    assert not repeated["changed"] and repeated["executable"] == str(entry)
    assert repeated["active"] == first and Path(repeated["config"]) == config
    assert config.read_bytes() == before
    assert run(entry, "setup", "--home", home, "--check")["status"] == "passed"
    assert run(entry, "--config", config, "doctor", "--probe")["probe"]["status"] == "passed"
    assert run(entry, "self-test", "--offline")["status"] == "passed"
    if args.smoke:
        print("Isolated offline install, repeat, probe and self-test passed.")
        return
    retained = exercise_projects(run, entry, work, home, env)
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
    assert run(entry, "distribution")["kind"] == "development"
    assert all(path.read_bytes() == content for path, content in retained.items())
    for database in retained:
        if database.suffix != ".sqlite3":
            continue
        with closing(sqlite3.connect(database)) as conn:
            conn.execute("PRAGMA user_version = 99")
        newer = database.read_bytes()
        run(entry, "rollback", error="incompatible_state")
        assert newer == database.read_bytes()
        database.write_bytes(retained[database])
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
    assert all(path.read_bytes() == content for path, content in retained.items())
    assert before == config.read_bytes()
    print("Offline install, repeat, probe, self-test, distinct release, recovery and restoration passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--wheelhouse", type=Path, required=True)
    parser.add_argument("--with-mcp", action="store_true")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--powershell", action="store_true", help="Exercise the optional install.ps1 wrapper")
    group.add_argument("--shell", choices=SHELLS, help="Run install.py through the selected real shell")
    parser.add_argument("--smoke", action="store_true")
    options = parser.parse_args()
    options.wheel = options.wheel.resolve(strict=True)
    options.wheelhouse = options.wheelhouse.resolve(strict=True)
    if not __debug__:
        parser.error("Verification requires Python assertions")
    with proof_directory() as directory:
        exercise(options, Path(directory))
