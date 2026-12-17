"""W01–W40. Run the real installer and uninstaller in a disposable Windows account."""

from __future__ import annotations

import argparse
import base64
import csv
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
from contextlib import closing, contextmanager
from pathlib import Path

from scripts.build_windows_installer import check_bootstrap, digest, signature
from scripts.windows_runtime_check import check

UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\AAGStandalone_is1"


def registered():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL) as key:
            return Path(winreg.QueryValueEx(key, "InstallLocation")[0])
    except FileNotFoundError:
        return None


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value)
    return path


def folder():
    """Prefer a real second drive, never a subst drive or redirected root."""
    import ctypes
    for drive in os.listdrives():
        root = Path(drive)
        if (root.drive.lower() != os.environ["SystemDrive"].lower()
                and ctypes.windll.kernel32.GetDriveTypeW(drive) == 3 and root.resolve() == root):
            try:
                return tempfile.TemporaryDirectory(dir=root, prefix="aag-proof-")
            except OSError:
                pass
    return tempfile.TemporaryDirectory(prefix="aag-proof-")


def elapsed(start):
    return (time.monotonic_ns() - start) // 1_000_000


def cleanup(temporary, timeout=120):
    # Inno signals completion before its temporary process has finished
    # removing the staged Python tree and releasing _unins-done.tmp.
    deadline = time.monotonic() + timeout
    base = Path(temporary.name)
    while True:
        if not any(p.is_dir() for p in base.glob("is-*.tmp/aag")):
            try:
                temporary.cleanup()
                return
            except OSError as exc:
                if getattr(exc, "winerror", None) not in (5, 32, 145):
                    raise
        if time.monotonic() >= deadline:
            raise TimeoutError("Inno Setup did not finish cleaning up the staged runtime")
        time.sleep(0.25)


def unregister(base):
    # Also remove the disposable registration if a later assertion failed.
    installed = base / "AAG ação"
    if registered() == installed:
        uninstaller, = installed.glob("unins*.exe")
        subprocess.run([uninstaller, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"],
                       cwd=base, env=dict(os.environ, USERPROFILE=str(base / "profile")),
                       check=True, timeout=900)


@contextmanager
def recover(action, target):
    """Keep the failing check and report any subsequent cleanup failures separately."""
    try:
        yield
    except BaseException as primary:
        try:
            action(target)
        except Exception as secondary:
            detail = type(secondary).__name__
            if isinstance(secondary, subprocess.CalledProcessError):
                detail += f" (exit {secondary.returncode})"
            primary.add_note(f"Recovery {action.__name__} also failed with {detail}")
        raise
    else:
        action(target)


# This child runs under the installed private interpreter. Use the same wheel
# for a distinct test build. Never modify, reseal or publish the candidate.
def trial_pack(active, payload):
    """A separate disposable build fixture, never an artifact for distribution."""
    shutil.copytree(active, payload)
    manifest = payload / "manifest.json"
    data = json.loads(manifest.read_bytes())
    data["fixture"] = "synthetic pack upgrade"
    packages = payload / "packages"
    record, = packages.glob("agnostic_agent_governance-*.dist-info/RECORD")
    with record.open(encoding="utf8", newline="") as stream:
        rows = list(csv.reader(stream))
    for suffix in ("SKILL.md", "references/installation.md"):
        resource = "aag/packs/software-engineering/skills/initialize-aag/" + suffix
        path = packages / resource
        path.write_bytes(path.read_bytes() + b"\nSynthetic test update.\n")
        entry, = [row for row in rows if row[0] == resource]
        encoded = base64.urlsafe_b64encode(bytes.fromhex(digest(path))).decode().rstrip("=")
        entry[1:] = ["sha256=" + encoded, str(path.stat().st_size)]
        data["files"]["packages/" + resource] = digest(path)
    with record.open("w", encoding="utf8", newline="") as stream:
        csv.writer(stream).writerows(rows)
    data["files"][record.relative_to(payload).as_posix()] = digest(record)
    manifest.write_text(json.dumps(data), encoding="ascii")


LIFECYCLE = """
import json, stat, sys, time, uuid
from pathlib import Path
from aag.adapters import standalone as install
from aag.adapters.standalone_files import digest, inspect_home, verify
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest
home, payload = map(Path, sys.argv[1:])
state = home / 'state'
receipt = state / 'standalone.json'
initial = json.loads(receipt.read_bytes())
skill = Path.home() / ".copilot/skills/initialize-aag"
previous = {p: digest(p) for p in (skill / "SKILL.md", skill / "references/installation.md")}
manifest = payload / 'manifest.json'
expected = digest(manifest)

def denied(call):
    try:
        call()
    except (GovernanceError, OSError):
        return
    raise AssertionError('Expected refusal')

def execute(mode):
    options = home, payload, expected, ['copilot-jetbrains'], mode, None
    preview = install.plan(*options)
    if mode == 'install' and preview['mode'] != 'recover':
        assert preview['mode'] == 'update'
    return install.apply(*options, canonical_digest(preview))

# W07, W39. Denied write and a junction to a direct local destination.
guard = state / 'guard'
guard.chmod(stat.S_IREAD)
try:
    denied(lambda: execute('install'))
    assert initial == json.loads(receipt.read_bytes())
finally:
    guard.chmod(stat.S_IWRITE)
import _winapi
redirect = home.parent / 'redirect'
_winapi.CreateJunction(str(home), str(redirect))
try:
    denied(lambda: inspect_home(redirect))
finally:
    redirect.rmdir()
foreign = home.parent / 'foreign'
foreign.mkdir()
(foreign / 'item').touch()
denied(lambda: inspect_home(foreign))

# W32–34. Refuse a changed payload, then reconcile a durable pre-activation intent.
extra = payload / 'unexpected'
extra.touch()
denied(lambda: verify(payload, expected))
extra.unlink()
assert initial == json.loads(receipt.read_bytes())
journal = state / 'installing.json'
journal.write_text(json.dumps(dict(schema=1, home=initial['home'], transaction=uuid.uuid4().hex,
    launcher_sha256=initial['launcher_sha256'])), encoding='ascii')
denied(lambda: execute('install'))
assert not journal.exists() and initial == json.loads(receipt.read_bytes())
start = time.monotonic_ns()
execute('install')
duration = (time.monotonic_ns() - start) // 1000000
current = json.loads(receipt.read_bytes())
assert initial['active'] == current['previous'] and current['active'] != initial['active']
assert all(digest(path) != sha for path, sha in previous.items())

# W35–36. Incompatible state never gets restored or migrated.
bad = home / 'runtime/state/coordination.sqlite3'
assert not bad.exists()
bad.write_bytes(b'unknown schema')
denied(lambda: execute('rollback'))
assert bad.read_bytes() == b'unknown schema' and current == json.loads(receipt.read_bytes())
bad.unlink()
execute('rollback')
assert json.loads(receipt.read_bytes())['active'] == initial['active']
assert all(digest(path) == sha for path, sha in previous.items())
print(duration)
"""

INTERRUPT = """
import json, stat, sys
from pathlib import Path
from aag.adapters.standalone import remove
home = Path(sys.argv[1])
current = json.loads((home / "state/standalone.json").read_bytes())
old, = set(current["versions"]) - {current["active"]}
locked = home / "versions" / old / "aag.exe"
locked.chmod(stat.S_IREAD)
try:
    remove(home, Path.cwd())
except PermissionError:
    assert (home / "state/removing.json").exists() and (home / "bin/aag.exe").is_file()
else:
    raise AssertionError("A failed deletion was reported as successful")
finally:
    locked.chmod(stat.S_IWRITE)
"""


def exercise(args, base):
    if registered() is not None or not __debug__:
        raise ValueError("Use an isolated Windows account without an existing AAG Standalone")
    installer = args.installer.resolve()
    initial_sha = digest(installer)
    signer = signature(installer)
    home, user, work = base / "AAG ação", base / "profile", base / "outside"
    work.mkdir()
    uv = put(user / ".local/share/uv/tools/agnostic-agent-governance/uv-receipt.toml", b"third party")
    manual = put(user / ".copilot/mcp-config.json", b'{"mcpServers":{"existing":{}}}')
    skills = user / ".copilot/skills"
    other = put(skills / "manual/SKILL.md", b"mine")
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "SystemDrive", "COMSPEC")}
    env.update(USERPROFILE=str(user), TEMP=str(base), TMP=str(base), PATH=str(Path(env["SystemRoot"]) / "System32"),
               LOCALAPPDATA=str(user / "AppData/Local"), APPDATA=str(user / "AppData/Roaming"))
    log = base / "setup.log"

    def run(exe, *options):
        start = time.monotonic_ns()
        result = subprocess.run([exe, "/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES",
                                 "/SP-", f"/LOG={log}", *options], env=env, cwd=work, timeout=900)
        if result.returncode:
            raise RuntimeError((exe.name, result.returncode, log.read_bytes()[-2000:]))
        return elapsed(start)

    def setup():
        return run(installer, f"/DIR={home}", "/TASKS=jetbrains")

    install_ms = setup()
    print("Setup complete", install_ms, flush=True)
    assert registered() == home and "uv:" in log.read_text("utf-8-sig")
    receipt = home / "state/standalone.json"
    snapshot = receipt.read_bytes()
    active = home / "versions" / json.loads(snapshot)["active"]
    metadata = json.loads((active / "manifest.json").read_bytes())
    launcher = home / "bin/aag.exe"
    assert signature(launcher) == signer == metadata["signer"]
    assert digest(launcher) == metadata["files"]["aag.exe"]
    assert metadata["wheel_sha256"] == args.wheel_sha and metadata["commit"] == args.commit
    assert not list(user.rglob("project.yaml")) and not list(work.rglob("project.yaml"))
    assert not list(home.glob("runtime/state/workspaces/*"))
    assert not (user / ".copilot/copilot-instructions.md").exists()
    skill = skills / "initialize-aag"
    assert "standalone" in (skill / "SKILL.md").read_text("utf-8").lower()
    assert list((skill / "references").glob("*.md"))
    check_bootstrap(skill)
    assert all((skills / name / "SKILL.md").exists() for name in (
        "aag-planning", "aag-implementation", "aag-code-review", "aag-bounded-change"))
    assert manual.read_bytes() == b'{"mcpServers":{"existing":{}}}'
    cli_ms, mcp_ms = check(home, work, env)
    print("CLI and MCP validated", cli_ms, mcp_ms, flush=True)
    config = home / "config/config.toml"
    settings = config.read_bytes() + b"\n# user settings\n"
    config.write_bytes(settings)
    inventory = put(home / "config/projects.json", b"[]")
    databases = list((home / "runtime/state").rglob("runs.sqlite3"))
    assert databases
    for path in databases:
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
            assert db.execute("PRAGMA user_version").fetchone()[0] == 4
    saved = {path: digest(path) for path in [config, inventory, *databases, manual, other, uv]}
    rerun_ms = setup()
    assert receipt.read_bytes() == snapshot
    print("Repeated setup verified", rerun_ms, flush=True)
    # W37. Hold the real server alive, wait for protocol readiness, try the exact writer access.
    with subprocess.Popen([launcher, "--workspace", work / "synthetic", "mcp"], env=env, cwd=work,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as server:
        server.stdin.write(b'{"jsonrpc":"2.0","id":1,"method":"ping"}\n')
        server.stdin.flush()
        assert json.loads(server.stdout.readline())["id"] == 1
        try:
            (home / "state/guard").open("a+b").close()
        except PermissionError:
            pass
        else:
            raise AssertionError("Running launcher allowed maintenance")
        server.stdin.close()
        assert server.wait(timeout=90) == 0
    fixture = base / "fixture"
    trial_pack(active, fixture)
    python = fixture / "python/python.exe"
    update = subprocess.check_output([python, "-I", "-B", "-c", LIFECYCLE, home, fixture],
                                     cwd=work, env=env, timeout=900)
    assert all(digest(p) == sha for p, sha in saved.items())
    reports = {"schema": 1, "commit": args.commit, "wheel_sha256": args.wheel_sha,
               "installer_sha256": initial_sha, "manifest_sha256": digest(active / "manifest.json"),
               "launcher_sha256": digest(launcher), "python": metadata["python"], "signer": signer,
               "metrics": {"installer_bytes": installer.stat().st_size,
                           "runtime_bytes": sum(p.stat().st_size for p in active.rglob("*") if p.is_file()),
                           "install_ms": install_ms, "cli_ms": cli_ms, "mcp_ms": mcp_ms,
                           "update_ms": int(update), "rerun_ms": rerun_ms,
                           "components": len(metadata["dependencies"]) + 2}}
    edited = put(skills / "aag-planning/SKILL.md", b"user edits")
    foreign = put(home / "worktrees/personal/note", b"local")
    uninstaller, = home.glob("unins*.exe")
    assert signature(uninstaller) == signer
    subprocess.run([python, "-I", "-B", "-c", INTERRUPT, home], env=env, cwd=work, timeout=300, check=True)
    run(uninstaller)
    assert not (home / "state/removing.json").exists()
    assert registered() is None and not launcher.exists() and not active.exists()
    assert all(digest(p) == sha for p, sha in saved.items()) and edited.read_bytes() == b"user edits"
    assert foreign.read_bytes() == b"local" and not (skill / "SKILL.md").exists()
    assert list(home.glob("uninstall-*.txt")) and digest(installer) == initial_sha
    other_drive = home.drive.casefold() != env["SystemDrive"].casefold()
    reports["checks"] = [f"W{i:02d}" for i in range(1, 41) if i != 4 or other_drive]
    return reports


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--installer", type=Path, required=True)
    parser.add_argument("--wheel-sha", required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    temporary = folder()
    base = Path(temporary.name).resolve()
    with recover(cleanup, temporary), recover(unregister, base):
        evidence = exercise(args, base)
    args.report.write_text(json.dumps(evidence, sort_keys=True), encoding="utf-8")
    print(json.dumps(evidence))
