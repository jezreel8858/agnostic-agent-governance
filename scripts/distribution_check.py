"""Consume a built wheel via a disposable PEP 503 index, or a verified Windows ZIP."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import tomllib
from contextlib import contextmanager
from email.parser import BytesParser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote
from zipfile import ZipFile

from install import snapshot, temporary_work
from install_check import SHELLS, _release, exercise_projects, shell_command

NAME = "agnostic-agent-governance"
MANAGERS = ("uv", "pipx", "pip")
SCRIPTS = "Scripts" if os.name == "nt" else "bin"
CLI = "aag.exe" if os.name == "nt" else "aag"


def identity(wheel):
    with ZipFile(wheel) as package:
        metadata, = (n for n in package.namelist() if n.endswith(".dist-info/METADATA"))
        fields = BytesParser().parsebytes(package.read(metadata))
        assert fields["Name"] == NAME
        version = fields["Version"]
        assert version == wheel.name.split("-")[1]
        resource = "aag/contracts/build.json"
        if resource in package.namelist():
            build = json.loads(package.read(resource))
            assert build["name"] == NAME and build["version"] == version
            return build
        return {"schema": 1, "name": NAME, "version": version, "kind": "development",
                "tag": None, "commit": None}


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@contextmanager
def index(root: Path, wheel: Path, dependencies: Path):
    """Serve only copies of wheel files, never the checkout, user cache or an alternate AAG."""
    simple = root / "simple"
    simple.mkdir(parents=True)
    for file in [wheel, *dependencies.glob("*.whl")]:
        project = re.sub(r"[-_.]+", "-", file.name.split("-")[0]).lower()
        if project == NAME and file != wheel:
            continue
        if not re.fullmatch("[a-z0-9]+(-[a-z0-9]+)*", project):
            raise ValueError("Unexpected wheel name")
        folder = simple / project
        folder.mkdir(exist_ok=True)
        copy = Path(shutil.copyfile(file, folder / file.name))
        with (folder / "index.html").open("a", encoding="utf-8") as page:
            page.write(f'<a href="{quote(copy.name)}#sha256={_digest(copy)}">{copy.name}</a>\n')
    with (simple / "index.html").open("w", encoding="utf-8") as page:
        for child in simple.iterdir():
            if child.is_dir():
                page.write(f'<a href="{child.name}/">{child.name}</a>\n')
    requests = []

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args):
            super().__init__(*args, directory=str(root))

        def log_message(self, *args):
            pass

        def do_GET(self):
            requests.append(self.path)
            super().do_GET()

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/simple/", requests
        finally:
            server.shutdown()
            thread.join()


def environment(work):
    # No user manager settings, Python paths, proxy credentials or Git on the consumer PATH.
    env = {key: os.environ[key] for key in
           ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "LANG", "LC_ALL") if key in os.environ}
    for directory in ("tmp", "bin", "cache", "profile"):
        (work / directory).mkdir(parents=True)
    for key in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "XDG_DATA_HOME",
                "XDG_CONFIG_HOME", "XDG_STATE_HOME"):
        env[key] = str(work / "profile")
    env.update(dict.fromkeys(("TMP", "TEMP", "TMPDIR"), str(work / "tmp")))
    restricted = Path(env["SYSTEMROOT"]) / "System32" if os.name == "nt" else work / "bin"
    env.update(PATH=str(restricted), USERNAME="fixture", LOGNAME="fixture",
               PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1",
               PYTHONUTF8="1", PIP_CONFIG_FILE=os.devnull, PIP_DISABLE_PIP_VERSION_CHECK="1",
               PIP_NO_INPUT="1", PIP_CACHE_DIR=str(work / "cache" / "pip"),
               XDG_CACHE_HOME=str(work / "cache"), UV_CACHE_DIR=str(work / "cache" / "uv"),
               UV_PYTHON_INSTALL_DIR=str(work / "python"), UV_TOOL_DIR=str(work / "uv"),
               UV_TOOL_BIN_DIR=str(work / "bin"), PIPX_HOME=str(work / "pipx"),
               PIPX_BIN_DIR=str(work / "bin"), PIPX_MAN_DIR=str(work / "man"),
               HTTP_PROXY="http://127.0.0.1:1", HTTPS_PROXY="http://127.0.0.1:1",
               NO_PROXY="127.0.0.1")
    return env


def runner(work, env):
    def run(*args, code=0, raw=False, error=None):
        process = subprocess.run(list(map(str, args)), cwd=work, env=env, timeout=900,
                                 encoding="utf-8", errors="replace", capture_output=True)
        if process.returncode != code:
            raise RuntimeError(f"{Path(args[0]).name} {args[1]} exited {process.returncode}: "
                               f"{process.stderr[-1200:]} {process.stdout[-600:]}")
        if error:
            assert json.loads(process.stderr)["error"]["code"] == error, process.stderr
            return
        return process.stdout if raw else json.loads(process.stdout)
    return run


def _check_repeated_plan(first, second):
    assert first["environment"]["architecture"] in {"AMD64", "ARM64", "x86"}
    assert second["environment"] == first["environment"]
    assert second["inputs_digest"] == first["inputs_digest"]
    assert second["plan_digest"] == first["plan_digest"]


def verify_launcher(run, entry, home, manager, mcp, installed):
    """Derive both expected paths from the isolated install, before trusting CLI output."""
    root = home.parent
    prefix = {
        "pip": root / "venv",
        "pipx": root / "pipx/venvs" / NAME,
        "uv": root / "uv" / NAME,
        "managed": home / "entry",
    }[manager]
    physical = prefix / "Scripts/aag.exe"
    python = physical.with_name("python.exe")
    expected = physical if manager == "pipx" and entry.is_symlink() else entry
    assert physical.is_file() and _digest(entry) == _digest(physical)
    if manager in {"pip", "managed"}:
        assert entry == physical
    if entry.is_symlink():
        assert manager == "pipx" and entry.resolve(strict=True) == physical
    assert Path(installed["prefix"]) == prefix and Path(installed["interpreter"]) == python
    assert Path(installed["executable"]) == expected
    project, user = root / "projeto café", root / "test user"
    project.mkdir(exist_ok=True)
    user.mkdir(exist_ok=True)
    flags = "--host", "codex", "--home", home, "--user-home", user
    args = ["--workspace", str(project), "--config", str(home / "config/config.toml"),
            "--runtime-dir", str(home / "runtime"), "mcp", "--window", "default",
            "--skill-scope", "user"]
    for launcher in dict.fromkeys((entry, physical)):
        command = expected if launcher == entry else physical
        cli = launcher, "--workspace", project, "onboard"
        repeat = manager == "pipx" and mcp and launcher == entry
        for action in ("inspect", "plan"):
            for selection in ((), ("--executable", launcher)):
                invocation = *cli, action, *flags, *selection
                result = run(*invocation)
                env = result["environment"]
                assert not result["conflicts"] and env["available"] and env["mcp"] == mcp
                assert Path(env["executable"]) == command and Path(env["interpreter"]) == python
                assert env["executable_digest"] == _digest(command)
                server = tomllib.loads(result["mcp_proposal"])["mcp_servers"]["aag"]
                assert Path(server["command"]) == command and server["args"] == args
                if repeat and action == "plan" and selection:
                    _check_repeated_plan(result, run(*invocation))
    # The consumer and runner may use byte-identical Python binaries.
    refused = run(entry, "--workspace", project, "onboard", "plan", *flags,
                  "--executable", sys.executable, code=1)
    assert "executable_mismatch" in refused["conflicts"]
    assert refused["environment"]["executable_digest"] is None and refused["mcp_proposal"] is None
    if entry.is_symlink():
        alias = user / CLI
        alias.symlink_to(physical)
        run(entry, "--workspace", project, "onboard", "plan", *flags, "--executable", alias,
            code=2, error="discovery_link_rejected")


def verify(run, entry, home, build, mcp, manager):
    assert run(entry, "--version") == {"version": build["version"]}
    assert "doctor" in run(entry, "--help", raw=True)
    installed = run(entry, "distribution")
    assert build.items() <= installed.items()
    assert Path(installed["prefix"]).resolve().is_relative_to(home.parent)
    expected = "unknown" if manager == "pip" else manager
    assert installed["installation"]["manager"] == expected, installed["installation"]
    if os.name == "nt":
        verify_launcher(run, entry, home, manager, mcp, installed)
    if manager == "pip":
        assert run(entry, "distribution", "--manager", "pip")["installation"]["manager"] == "pip"
    # Inspect the distribution loaded in the executable's own environment.
    modules = run(installed["interpreter"], "-I", "-B", "-c", """
import importlib.util, json, pathlib, sys
from importlib.metadata import distribution
d = distribution('agnostic-agent-governance')
if sys.argv[1] != 'managed':
    assert not d.read_text('direct_url.json')
for member in ('aag/contracts/v1/authorization.schema.json',
               'aag/packs/software-engineering/manifest.json',
               'aag/adapters/skills/seeds/mattpocock-tdd.json'):
    assert json.loads(pathlib.Path(d.locate_file(member)).read_bytes())
from aag.adapters.storage.modules import installed
for name, count in (('aag-agents', 9), ('aag-workflows', 8), ('aag-prompts', 11)):
    assert len(installed(name, {}).inspect()) == count
print(json.dumps([d.version, *(importlib.util.find_spec(n) is not None
                              for n in ('mcp', 'pytest', 'ruff'))]))
""", manager)
    assert modules == [build["version"], mcp, False, False], modules
    setup = run(entry, "setup", "--home", home)
    config = Path(setup["config"])
    config.write_bytes(config.read_bytes() + b"# retained\n")
    saved = config.read_bytes()
    assert run(entry, "setup", "--home", home)["status"] == "passed"
    assert config.read_bytes() == saved
    doctor = entry, "--config", config, "doctor", "--probe"
    report = run(*doctor, *(["--mcp"] if mcp else []))
    assert report["installation"]["executable"] == installed["executable"]
    assert report["probe"]["status"] == "passed"
    if mcp:
        assert not {"work_context", "memory_query"}.intersection(report["mcp_tools"])
        assert any(i["code"] == "mcp_stdio" and i["status"] == "passed" for i in report["items"])
    else:
        unavailable = run(*doctor, "--mcp", code=1)
        assert any(i["code"] == "optional_dependency_missing" and i["status"] == "failed"
                   for i in unavailable["items"])
    assert run(entry, "self-test", "--offline")["status"] == "passed"


def requirement(manager, mcp, version, python):
    # Split the CLI examples across the matrix. pip always exercises exact MCP resolution.
    if not mcp:
        return NAME
    pin = manager == "pip" or python != (3, 13)
    return NAME + "[mcp]" + (f"=={version}" if pin else "")


def online(work, wheel, dependencies, managers, *, skill_output=None):
    build = identity(wheel)
    if dependencies is None:
        dependencies = work / "downloads"
        # Preparation only, using the operator's approved pip configuration.
        prepared = subprocess.run(
            [sys.executable, "-I", "-m", "pip", "download", "--only-binary=:all:",
             "--dest", dependencies, f"{wheel}[mcp]", "pip>=23"],
            cwd=work, capture_output=True, timeout=600)
        if prepared.returncode:
            raise RuntimeError("Cannot prepare dependencies from configured index")
    uv = shutil.which("uv", path=str(Path(sys.executable).parent)) or shutil.which("uv")
    if "uv" in managers and not uv:
        raise RuntimeError("Install uv and pipx in the test runner")
    with index(work / "index", wheel, dependencies) as (url, requests):
        for manager in managers:
            for mcp in (False, True):
                profile = "mcp" if mcp else "minimal"
                root = work / f"{manager} {profile}"
                env = environment(root)
                env["PIP_INDEX_URL"] = url
                run = runner(root, env)
                spec = requirement(manager, mcp, build["version"], sys.version_info[:2])
                entry = root / "bin" / CLI
                print(f"Testing {manager}, {spec} against isolated index.", flush=True)
                requests.clear()
                if manager == "uv":
                    run(uv, "--no-config", "--no-python-downloads", "tool", "install",
                        "--python", sys.executable, "--default-index", url, spec, raw=True)
                elif manager == "pipx":
                    run(sys.executable, "-I", "-m", "pipx", "install", "--backend", "pip",
                        "--fetch-python", "never", "--python", sys.executable,
                        "--index-url", url, spec, raw=True)
                else:
                    run(sys.executable, "-I", "-m", "venv", root / "venv", raw=True)
                    scripts = root / "venv" / SCRIPTS
                    python = scripts / ("python.exe" if os.name == "nt" else "python")
                    run(python, "-I", "-m", "pip", "install", "--index-url", url, spec, raw=True)
                    entry = scripts / CLI
                assert f"/simple/{NAME}/" in requests
                assert f"/simple/{NAME}/{quote(wheel.name)}" in requests
                verify(run, entry, root / "home", build, mcp, manager)
                if manager == "pip" and not mcp:
                    builder = Path(__file__).resolve().with_name("build_skills.py")
                    target = skill_output or root / "skills"
                    hashes = run(python, "-I", "-B", builder, "--output", target)
                    if hashes != {p.name: _digest(p) for p in target.iterdir()}:
                        raise ValueError("Skill archive changed after generation")
                    print("Verified skill ZIPs from minimal installed wheel:", hashes, flush=True)
                print(f"{manager} installed {spec} from loopback and passed ({profile}).", flush=True)


def transfer(scripts, wheel, kit, sha256):
    transferred = Path(shutil.copyfile(kit, scripts / kit.name))
    if _digest(transferred) != sha256:
        raise ValueError("Transferred ZIP differs from trusted SHA-256")
    with ZipFile(transferred) as package:
        if hashlib.sha256(package.read("wheels/" + wheel.name)).hexdigest() != _digest(wheel):
            raise ValueError("Transferred ZIP does not contain the expected wheel")
    return transferred


def maintain(run, scripts, original, home, first, retained):
    """Build a private second kit from the first kit's verified offline dependencies."""
    state = home / "runtime" / "state"
    assert state / "coordination.sqlite3" in retained, "Lifecycle proof requires Git coordination"
    assert len([p for p in retained if p.name == "runs.sqlite3"]) == 2
    build = scripts.parent / "build"
    build.mkdir()
    package, mcp = snapshot(original, build)
    candidate = _release(package, build)
    package.unlink()  # Only dependency wheels belong in the private builder input.
    expected = identity(candidate)
    assert expected["kind"] == "development" and expected["commit"] is expected["tag"] is None
    assert expected["version"] != first["active"]["version"]
    builder = Path(__file__).resolve().with_name("build_offline_kit.py")
    run(sys.executable, "-B", builder, "--wheel", candidate, "--wheelhouse", build / "wheels",
        "--profile", "mcp" if mcp else "minimal", "--output", build, raw=True)
    kit, = build.glob("*.zip")
    sha = _digest(kit)
    second = transfer(scripts, candidate, kit, sha)
    entry = Path(first["executable"])
    pointer = home / "entry/Lib/site-packages/aag.pth"
    before = pointer.read_bytes()
    executable = _digest(entry)

    def check(active):
        assert _digest(entry) == executable and active["mcp"] == mcp
        assert run(entry, "--version")["version"] == active["version"]
        assert run(entry, "upgrade", "--check")["active"] == active
        assert Path(run(entry, "distribution")["executable"]) == entry
        assert all(path.read_bytes() == data for path, data in retained.items())

    # Keep the trusted bootstrap intact and change only the declared ABI.
    invalid = build / "incompatible.zip"
    with ZipFile(kit) as source, ZipFile(invalid, "x") as dest:
        for item in source.namelist():
            data = source.read(item)
            if item == "manifest.json":
                data = json.dumps(dict(json.loads(data), abi="incompatible")).encode()
            dest.writestr(item, data)
    rejected = transfer(scripts, candidate, invalid, _digest(invalid))
    run(sys.executable, "-I", "-B", rejected, "--home", home, "--upgrade", code=2, error="invalid_kit")
    assert pointer.read_bytes() == before
    check(first["active"])

    command = sys.executable, "-I", "-B", second, "--home", home
    assert _digest(second) == sha
    updated = run(*command, "--upgrade")
    active = updated["active"]
    assert updated["changed"] and updated["previous"] == first["active"]
    assert updated["executable"] == str(entry) and active["id"] != first["active"]["id"]
    assert active["sha256"] == _digest(candidate) and active["version"] == expected["version"]
    assert expected.items() <= run(entry, "distribution").items()
    check(active)
    assert _digest(second) == sha
    reverted = run(*command, "--rollback")
    assert reverted["changed"] and reverted["previous"] == active
    assert reverted["executable"] == str(entry) and reverted["active"] == first["active"]
    check(first["active"])
    print(f"ZIP lifecycle: incompatible ABI refused, upgrade to {active['version']} (ZIP {sha}), "
          f"rollback to {first['active']['version']}, stable entry, profile and state preserved.")


def offline(work, wheel, kit, sha256, shell, *, lifecycle=False):
    scripts = work / "bootstrap"
    scripts.mkdir()
    transferred = transfer(scripts, wheel, kit, sha256)
    home = work / "home"
    env = environment(work)
    env.update(PIP_NO_INDEX="1", PIP_NO_CACHE_DIR="1")
    run = runner(work, env)
    bootstrap = sys.executable, "-I", "-B", transferred, "--home", home
    command, witness = shell_command(bootstrap, scripts, env, shell)
    first = run(*command)
    assert witness.read_text(encoding="ascii").strip() == shell
    entry = Path(first["executable"])
    mcp = kit.name.endswith("-mcp.zip")
    assert first["changed"] and first["active"]["mcp"] == mcp
    verify(run, entry, home, identity(wheel), mcp, "managed")
    retained = exercise_projects(run, entry, work, home, env)
    repeated = run(*bootstrap)
    assert not repeated["changed"] and repeated["active"] == first["active"]
    assert repeated["executable"] == str(entry)
    if lifecycle:
        from onboarding_check import exercise

        exercise(entry, work / "onboarding")
        assert _digest(transferred) == sha256
        maintain(run, scripts, transferred, home, first, retained)
        assert _digest(transferred) == sha256
    assert run(*bootstrap, "--uninstall")["status"] == "planned"
    assert entry.exists()
    assert run(*bootstrap, "--uninstall", "--apply")["status"] == "passed"
    assert not entry.exists()
    assert all(path.read_bytes() == content for path, content in retained.items())
    print(f"Verified {shell}: {kit.name} installed, repeated and removed with data preserved.")


def proof_directory():
    if os.name == "nt":
        return temporary_work("aag ação ")
    base = Path(os.environ.get("RUNNER_TEMP") or tempfile.gettempdir()).resolve(strict=True)
    if any((p / ".git").exists() or (p / ".aag/project.yaml").exists()
           for p in (base, *base.parents)):
        raise ValueError("Choose a temporary directory outside any workspace")
    return tempfile.TemporaryDirectory(prefix="aag ação ", dir=base)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--kit", type=Path)
    choice.add_argument("--wheelhouse", type=Path)
    parser.add_argument("--manager", action="append", choices=MANAGERS,
                        help="Focus a local retry on one manager; default tests all three")
    parser.add_argument("--sha256")
    parser.add_argument("--skill-output", type=Path, help="Save both skill ZIPs from pip minimal")
    parser.add_argument("--shell", choices=SHELLS[:4])
    parser.add_argument("--kit-lifecycle", action="store_true",
                        help="Exercise offline upgrade and rollback with a second, synthetic ZIP")
    options = parser.parse_args()
    if not __debug__:
        parser.error("Verification requires Python assertions")
    if bool(options.kit) != bool(options.sha256) or bool(options.kit) != bool(options.shell):
        parser.error("Supply --kit, --sha256 and --shell together")
    if options.kit and options.manager:
        parser.error("--manager applies only to index installations")
    if options.skill_output and (options.kit or "pip" not in (options.manager or MANAGERS)):
        parser.error("--skill-output requires the pip index installation")
    if options.kit_lifecycle and not options.kit:
        parser.error("--kit-lifecycle requires --kit")
    artifact = options.wheel.resolve(strict=True)
    with proof_directory() as directory:
        target = Path(directory)
        print(f"Python {sys.version.split()[0]}, {sys.platform}, drive {target.drive or '/'}, "
              f"restricted PATH, wheel sha256={_digest(artifact)}", flush=True)
        if os.name == "nt":
            import ctypes
            print(f"Windows IsUserAnAdmin={ctypes.windll.shell32.IsUserAnAdmin()}", flush=True)
        if options.kit:
            offline(target, artifact, options.kit, options.sha256, options.shell,
                    lifecycle=options.kit_lifecycle)
        else:
            online(target, artifact, options.wheelhouse, options.manager or MANAGERS,
                   skill_output=options.skill_output.absolute() if options.skill_output else None)
