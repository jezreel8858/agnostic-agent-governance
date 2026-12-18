"""Local wheel activation. The bootstrap path imports only the standard library.

The stable environment owns the console stub and has no dependencies. One
atomically replaced .pth selects the complete candidate environment.
No executable, imported module or database has to be replaced on Windows.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import tomllib
import uuid
from contextlib import ExitStack
from email.parser import BytesParser
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from aag.adapters.installation_files import record_environment, uninstall
from aag.adapters.storage.locking import WorkspaceLock
from aag.adapters.storage.schema import inspect_state
from aag.domain.errors import GovernanceError

# Advance this compatibility identifier if a release cannot safely use older
# state (including non-SQLite formats). Unknown releases are never activated.
STATE_CONTRACT = "aag-1/sqlite-4/documents-1/coordination-1"
_LEGACY_CONTRACT = "aag-1/sqlite-4"
_PACKAGE = "agnostic-agent-governance"
# pip generates the stable executable once. A release changing this target
# needs a new installation, even if its own console script works in isolation.
_CONSOLE_SCRIPT = "aag.interfaces.cli:main"
_BIN = Path("Scripts" if os.name == "nt" else "bin")
_PYTHON = _BIN / ("python.exe" if os.name == "nt" else "python")
_COMMAND = _BIN / ("aag.exe" if os.name == "nt" else "aag")
_SITE = (Path("Lib") if os.name == "nt" else
         Path(f"lib/python{sys.version_info.major}.{sys.version_info.minor}")) / "site-packages"
_RESTART = "Restart MCP servers before resuming work. Running processes retain their version."


def _conflict() -> GovernanceError:
    return GovernanceError("installation_conflict", "Inspect the existing installation and TOML. "
                           "Use a dedicated home with regular files and a valid runtime_dir.")


def _exclude_standalone(home: Path) -> None:
    if any(os.path.lexists(home / name) for name in ("state/standalone.json", "state/installing.json", "bin/aag.exe")):
        raise GovernanceError("installation_conflict", "Use the Windows setup or a separate managed home")


def _local(home: Path, path: Path) -> Path:
    if path.resolve() != path or not path.is_relative_to(home):
        raise _conflict()
    return path


def _setup(home: Path, *, check: bool, dry_run: bool) -> dict:
    from aag.adapters.storage.paths import private_path

    config = _local(home, home / "config" / "config.toml")
    private_path(config)
    planned = []
    for name in ("config", "bundles", "backups"):
        directory = _local(home, home / name)
        private_path(directory)
        if directory.exists() and not directory.is_dir():
            raise _conflict()
        if not directory.exists():
            planned.append(directory)
    runtime = home / "runtime"
    if config.exists():
        if not config.is_file() or config.stat().st_nlink != 1:
            raise _conflict()
        try:
            value = tomllib.loads(config.read_text(encoding="utf-8-sig")).get("runtime_dir")
        except (ValueError, RecursionError) as exc:
            raise _conflict() from exc
        if not isinstance(value, str) or not value.strip() or "\0" in value:
            raise _conflict()
        path = Path(value).expanduser()
        if (path.drive or path.root) and not path.is_absolute():
            raise _conflict()
        runtime = (config.parent / path).resolve()
    else:
        _local(home, runtime)
        planned.append(config)
    if runtime.exists() and not runtime.is_dir():
        raise _conflict()
    for name in ("state", "tmp", "cache", "logs"):
        private_path(runtime / name)
    if not check and not dry_run:
        for item in planned:
            if item == config:
                # Link once with no overwrite, even if another setup just ran.
                with tempfile.NamedTemporaryFile(dir=config.parent, delete=False) as tmp:
                    tmp.write(b'runtime_dir = "../runtime"\n')
                try:
                    os.link(tmp.name, config)
                except FileExistsError as exc:
                    raise _conflict() from exc
                finally:
                    Path(tmp.name).unlink(missing_ok=True)
            else:
                item.mkdir(parents=True, exist_ok=True)
    return {
        "status": "failed" if check and planned else "planned" if dry_run else "passed",
        "config": str(config), "runtime": str(runtime),
        "created" if not (check or dry_run) else "missing": list(map(str, planned)),
    }


def _run(*args, cwd: Path, step: str) -> str:
    # Disable arbitrary pip configuration, caches and user site overrides.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PIP_", "PYTHON", "AAG_"))}
    env.update(PIP_CONFIG_FILE=os.devnull, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1",
               TMPDIR=str(cwd), TEMP=str(cwd), TMP=str(cwd))
    try:
        proc = subprocess.run(
            list(map(str, args)), env=env, cwd=cwd, check=True, timeout=600,
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise GovernanceError("installation_failed", f"{step} failed. Check Python, permissions "
                              "and wheel dependencies. The active selection was not changed.") from exc
    return proc.stdout.decode("utf-8", errors="replace").strip()


def _metadata(wheel: Path, *, offline: bool):
    with ZipFile(wheel) as archive:
        names = [n for n in archive.namelist()
                 if n.count("/") == 1 and n.endswith(".dist-info/METADATA")]
        if len(names) != 1:
            raise GovernanceError("invalid_wheel", "Expected one distribution per wheel")
        meta = BytesParser().parsebytes(archive.read(names[0]))
        # --no-index alone cannot prevent pip from following direct URL requirements.
        if offline and any("@" in str(req) for req in meta.get_all("Requires-Dist", [])):
            raise GovernanceError("offline_source", "Direct references are not offline dependencies")
        return meta


def _pip_sources(wheelhouse: Path | None, work: Path) -> list:
    if wheelhouse is None:
        return []
    if not wheelhouse.is_dir():
        raise GovernanceError("offline_source", "Provide a local directory of wheels")
    # pip expands HTML under --find-links, even with --no-index. Expose only a
    # private snapshot of validated archives, never the original directory.
    links = work / "wheels"
    links.mkdir()
    for path in wheelhouse.iterdir():
        if path.suffix.lower() == ".whl":
            if path.is_symlink() or not path.is_file():
                raise GovernanceError("offline_source", "Expected regular local wheel files")
            staged = links / path.name
            shutil.copyfile(path, staged)
            _metadata(staged, offline=True)
    return ["--no-index", "--find-links", links.as_uri()]


def _discard(home: Path, created: Path) -> None:
    # Only the unpublished directory created by this process is disposable.
    if created.resolve() == created and created.parent in (home, home / "versions"):
        shutil.rmtree(created, ignore_errors=True)


def _locked_requirements(requirements: Path, work: Path, wheel: Path, with_mcp: bool) -> Path:
    lock = work / "requirements.lock"
    shutil.copyfile(requirements, lock)
    lines = lock.read_text(encoding="ascii").splitlines()
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    version = _metadata(wheel, offline=True)["Version"]
    package = _PACKAGE + ("[mcp]" if with_mcp else "")
    if (f"{package}=={version} --hash=sha256:{digest}" not in lines
            or not all(re.fullmatch(r"[a-zA-Z0-9._-]+(?:\[mcp\])?==[a-zA-Z0-9.!+_-]+ "
                                    r"--hash=sha256:[a-f0-9]{64}", line) for line in lines)):
        raise GovernanceError("offline_source", "Expected exact wheel, profile and local hashed pins")
    return lock


def _candidate(home: Path, wheel: Path, wheelhouse: Path | None, with_mcp: bool,
               work: Path, pending: ExitStack, requirements: Path | None = None) -> dict:
    sources = _pip_sources(wheelhouse, work)
    requested = [str(wheel) + ("[mcp]" if with_mcp else "")]
    if requirements is not None:
        if not sources:
            raise GovernanceError("offline_source", "Hashed installation requires a local snapshot")
        lock = _locked_requirements(requirements, work, wheel, with_mcp)
        requested = ["--require-hashes", "-r", str(lock)]
    target = home / "versions" / uuid.uuid4().hex[:12]
    target.mkdir(parents=True)
    pending.callback(_discard, home, target)
    _run(sys.executable, "-I", "-m", "venv", "--copies", target,
         cwd=work, step="Create isolated environment")
    python = target / _PYTHON
    _run(python, "-I", "-m", "pip", "--disable-pip-version-check", "--no-cache-dir", "install",
         "--only-binary=:all:", *sources, *requested,
         cwd=work, step="Install candidate")
    _run(python, "-I", "-m", "pip", "--disable-pip-version-check", "check",
         cwd=work, step="Check candidate dependencies")
    record_environment(target)
    selected = {"id": target.name, "mcp": with_mcp,
                "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest()}
    if requirements:
        selected["requirements_sha256"] = hashlib.sha256(lock.read_bytes()).hexdigest()
    return selected


def _prepare_entry(home: Path, package: dict, wheel: Path, work: Path, pending: ExitStack) -> None:
    entry = home / "entry"
    entry.mkdir()
    pending.callback(_discard, home, entry)
    _run(sys.executable, "-I", "-m", "venv", "--copies", "--without-pip", entry, cwd=work,
         step="Create stable environment")
    # Ask pip to generate the official console script for the stable interpreter
    # in a temporary prefix. Only that script belongs to the empty entry venv.
    staged = work / "prefix"
    python = home / "versions" / package["id"] / _PYTHON
    _run(python, "-I", "-m", "pip", "--python", entry / _PYTHON, "--disable-pip-version-check",
         "--no-cache-dir", "install", "--no-deps", "--no-index", "--prefix", staged, wheel,
         cwd=work, step="Generate entry point")
    shutil.copy2(staged / _COMMAND, entry / _COMMAND)
    record_environment(entry, entry / _SITE / "aag.pth")


def _selection(active: dict, previous: dict | None) -> str:
    if not re.fullmatch("[0-9a-f]{12}", active["id"]):
        raise _conflict()
    data = json.dumps({"active": active, "previous": previous}, sort_keys=True, ensure_ascii=True)
    # Process the installed distribution's own .pth files (notably pywin32).
    # Only a validated hexadecimal id enters this fixed, ASCII-only instruction.
    relative = (Path("..") / "versions" / active["id"] / _SITE).as_posix()
    return (f"# {data}\nimport os, site, sys; "
            f"p = os.path.abspath(os.path.join(sys.prefix, '{relative}')); "
            "p in sys.path or site.addsitedir(p)\n")


def _current(home: Path, pointer: Path) -> tuple[dict, dict | None]:
    try:
        content = pointer.read_text(encoding="ascii")
        data = json.loads(content.splitlines()[0][2:])
        for item in [data["active"]] + ([data["previous"]] if data["previous"] else []):
            if not re.fullmatch("[0-9a-f]{12}", item["id"]) or type(item["mcp"]) is not bool:
                raise _conflict()
            _local(home, home / "versions" / item["id"] / _SITE)
        if content != _selection(data["active"], data["previous"]):
            raise _conflict()
        return data["active"], data["previous"]
    except (IndexError, KeyError, ValueError, TypeError) as exc:
        raise _conflict() from exc


def _validate(home: Path, selected: dict, work: Path, *, entry: bool = False,
              replacing: bool = False) -> None:
    candidate = home / "versions" / selected["id"]
    environment = home / "entry" if entry else candidate
    if not all((environment / exe).is_file() for exe in (_PYTHON, _COMMAND)):
        raise GovernanceError("incompatible_installation", "Managed executable missing")
    code = (
        "import aag,json,sys,sysconfig; from pathlib import Path; from importlib.metadata import distribution; "
        "from aag.adapters.installation import STATE_CONTRACT; "
        "from aag.packs import load_default_policy; load_default_policy(); "
        + ("import mcp.server, mcp.client.stdio; " if selected["mcp"] else "")
        + f"package = distribution('{_PACKAGE}'); "
        "scripts = [ep.value for ep in package.entry_points.select(group='console_scripts', name='aag')]; "
        "print(json.dumps([scripts, STATE_CONTRACT, package.version, sys.implementation.cache_tag, "
        "sysconfig.get_platform(), sysconfig.get_config_var('SOABI'), "
        "str(Path(aag.__file__).resolve())]))"
    )
    identity = json.loads(_run(environment / _PYTHON, "-I", "-B", "-c", code,
                               cwd=work, step="Verify package"))
    version = json.loads(_run(environment / _COMMAND, "--version", cwd=work,
                              step="Verify executable"))["version"]
    expected = [[_CONSOLE_SCRIPT], STATE_CONTRACT, selected["version"], sys.implementation.cache_tag,
                sysconfig.get_platform(), sysconfig.get_config_var("SOABI"),
                str((candidate / _SITE / "aag" / "__init__.py").resolve())]
    # An independent new installer can replace a legacy active environment.
    # It must never activate one, including via rollback.
    if replacing and entry and isinstance(identity, list) and identity[1:2] == [_LEGACY_CONTRACT]:
        expected[1] = _LEGACY_CONTRACT
    if identity != expected or selected["version"] != version:
        raise GovernanceError("incompatible_installation",
                              "Check the console entry point, Python ABI, package and state contract")


def _check_state(home: Path, config: Path | None, runtime: Path | None,
                 *, bootstrap: bool) -> None:
    # A standalone bootstrap has no site packages. Its explicit home supplies
    # the managed runtime. The installed CLI checks its selected runtime too.
    settings = _setup(home, dry_run=True, check=True)
    managed = Path(settings["config"])
    if not managed.exists() and (home / "entry").exists():
        raise GovernanceError("invalid_local_config", "Recover the operator TOML before switching")
    roots = {Path(settings["runtime"]) / "state"}
    if not bootstrap:
        from aag.adapters.storage.paths import resolve_paths

        roots.add(resolve_paths(runtime, config).state)
        if managed.exists():
            roots.add(resolve_paths(None, managed, {}).state)
    for state in roots:
        inspect_state(state)


def _manager_receipt(prefix: Path) -> str | None:
    """Recognize local manager receipts, without executing a tool or returning URLs."""
    pipx = prefix / "pipx_metadata.json"
    uv = prefix / "uv-receipt.toml"
    if pipx.is_file() and not uv.exists() and pipx.stat().st_size <= 1_048_576:
        package = json.loads(pipx.read_bytes())["main_package"]
        if package["package"] == _PACKAGE and {"aag", "aag.exe"}.intersection(package["apps"]):
            return "pipx"
    if uv.is_file() and not pipx.exists() and uv.stat().st_size <= 1_048_576:
        tool = tomllib.loads(uv.read_text(encoding="utf-8"))["tool"]
        if (any(item.get("name") == _PACKAGE for item in tool["requirements"])
                and any(item.get("name") in ("aag", "aag.exe") for item in tool["entrypoints"])):
            return "uv"
    return None


def installation_origin(*, declared: str | None) -> dict:
    from aag.contracts.distribution import standalone_entry

    prefix = Path(sys.prefix).resolve()
    manager, evidence = "unknown", "No matching local tool receipt"
    try:
        pointer = prefix / _SITE / "aag.pth"
        if standalone_entry():
            manager, evidence = "standalone", "Active private interpreter, package and matching launcher"
        elif prefix.name == "entry" and pointer.is_file():
            active, _ = _current(prefix.parent, _local(prefix.parent, pointer))
            selected = prefix.parent / "versions" / active["id"] / _SITE
            if Path(__file__).resolve().is_relative_to(selected):
                manager, evidence = "managed", "Active AAG selector and loaded package"
        elif Path(__file__).resolve().is_relative_to(prefix / _SITE):
            tool = _manager_receipt(prefix)
            if tool:
                manager, evidence = tool, "Matching local tool receipt and loaded package"
            elif (distribution(_PACKAGE).read_text("INSTALLER") or "").strip() == "pip":
                evidence = "pip installed the package. The environment owner is unconfirmed"
    except (GovernanceError, ValueError, TypeError, KeyError, AttributeError, OSError,
            PackageNotFoundError, RecursionError):
        evidence = "Cannot confirm a local installation receipt"
    if manager == "unknown" and declared in ("uv", "pipx", "pip"):
        manager, evidence = declared, "Declared by operator, unverified"
    guidance = {
        "standalone": "Use the verified Windows setup for maintenance. Keep the stable bin/aag.exe entry.",
        "managed": "Inspect locally with aag upgrade --check. Use a verified kit or wheel.",
        "uv": "Confirm the tool with uv tool list. Use uv tool upgrade or uninstall.",
        "pipx": "Confirm the environment with pipx list. Use pipx upgrade or uninstall.",
        "pip": "Use the isolated environment Python with -m pip install --upgrade or uninstall.",
        "unknown": "Confirm the environment owner first. Inspect guidance with distribution --manager.",
    }
    return {"manager": manager, "evidence": evidence, "guidance": guidance[manager]}


def _replace(pointer: Path, content: bytes) -> None:
    tmp = tempfile.NamedTemporaryFile(dir=pointer.parent, delete=False)
    try:
        with tmp:
            tmp.write(content)
        os.replace(tmp.name, pointer)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def _activate(home: Path, pointer: Path, selected: dict, active: dict | None,
              pending: ExitStack) -> None:
    """Commit only after the operator's actual command can start the new release."""
    original = pointer.read_bytes() if active else None
    _replace(pointer, _selection(selected, active).encode("ascii"))
    try:
        _validate(home, selected, home, entry=True)
    except BaseException:
        if original is not None:
            try:
                _replace(pointer, original)
            except OSError as exc:
                # Never remove a version the selector may still reference.
                pending.pop_all()
                raise GovernanceError(
                    "installation_recovery_required",
                    "Cannot restore the prior selection. Keep both environments. "
                    "Inspect the selector and use a trusted independent CLI to recover.",
                ) from exc
        raise
    pending.pop_all()


def manage(*, command: str, home: Path | None, wheel: Path | None = None,
           wheelhouse: Path | None = None, with_mcp: bool = False,
           config: Path | None = None, runtime: Path | None = None,
           check: bool = False, dry_run: bool | None = None, bootstrap: bool = False,
           requirements: Path | None = None, declared: str | None = None) -> dict:
    """Bootstrap, inspect or atomically change a dedicated operator installation."""
    if command == "origin":
        return installation_origin(declared=declared)
    if command not in {"setup", "install", "upgrade", "rollback", "uninstall"}:
        raise GovernanceError("invalid_selection", "Choose a local installation command")
    if home is None:
        if command == "uninstall" or installation_origin(declared=None)["manager"] != "managed":
            raise GovernanceError("installation_required", "Use the managed executable or --home")
        home = Path(sys.prefix).parent
    if command == "uninstall" and home.expanduser().absolute() != home.expanduser().resolve():
        raise _conflict()
    home = home.expanduser().resolve()
    from aag.adapters.storage.paths import private_path

    private_path(home)
    try:
        if command == "setup":
            return _setup(home, dry_run=bool(dry_run), check=check)
        _exclude_standalone(home)
        if sys.version_info[:2] not in ((3, 12), (3, 13)):
            raise GovernanceError("unsupported_python", "Choose Python 3.12 or 3.13")
        pointer = _local(home, home / "entry" / _SITE / "aag.pth")
        _local(home, home / "versions")
        _local(home, home / "entry" / _COMMAND)
        if command != "install" and not pointer.is_file():
            raise GovernanceError("installation_required", "Run the local bootstrap first")
        if command == "uninstall":
            lock = _local(home, home / "installation.lock")
            if not lock.is_file() or lock.stat().st_nlink != 1:
                raise _conflict()
            with WorkspaceLock(lock):
                active, previous = _current(home, pointer)
                selected = {item["id"] for item in (active, previous) if item}
                return uninstall(home, pointer, selected, dry_run=dry_run is not False)
        if check:
            active, previous = _current(home, pointer)
            _validate(home, active, home, entry=True)
            _check_state(home, config, runtime, bootstrap=bootstrap)
            return _report(home, active, previous, False)
        if command == "install":
            _setup(home, dry_run=True, check=False)
        with WorkspaceLock(_local(home, home / "installation.lock")), ExitStack() as pending:
            _exclude_standalone(home)
            active, previous = _current(home, pointer) if pointer.exists() else (None, None)
            if active is None and (command != "install" or (home / "entry").exists()):
                raise _conflict()
            if requirements and active and active["mcp"] != with_mcp:
                raise GovernanceError("incompatible_installation", "Select the matching kit profile")
            with tempfile.TemporaryDirectory(dir=home, prefix="stage-") as temp:
                work = Path(temp)
                if active and command != "rollback":
                    _validate(home, active, work, entry=True, replacing=command == "upgrade")
                _check_state(home, config, runtime, bootstrap=bootstrap)
                if command == "rollback":
                    if not previous:
                        raise GovernanceError("rollback_unavailable", "No previous installation")
                    if previous["mcp"] != active["mcp"]:
                        raise _conflict()
                    _validate(home, previous, work)
                    selected = previous
                else:
                    if not wheel or not wheel.is_file() or wheel.suffix != ".whl":
                        raise GovernanceError("invalid_wheel", "Select a local AAG wheel")
                    staged = work / wheel.name
                    shutil.copyfile(wheel, staged)
                    meta = _metadata(staged, offline=wheelhouse is not None)
                    if meta["Name"] != _PACKAGE or not meta["Version"]:
                        raise GovernanceError("invalid_wheel", "Expected the AAG distribution")
                    if active and command == "install":
                        if (active["sha256"] != hashlib.sha256(staged.read_bytes()).hexdigest()
                                or (requirements and active.get("requirements_sha256")
                                    != hashlib.sha256(requirements.read_bytes()).hexdigest())
                                or active["mcp"] != with_mcp):
                            raise GovernanceError("installation_exists", "Use upgrade for a different wheel")
                        _setup(home, dry_run=False, check=False)
                        return _report(home, active, previous, False)
                    selected = _candidate(home, staged, wheelhouse.resolve() if wheelhouse else None,
                                          active["mcp"] if active else with_mcp, work, pending,
                                          requirements)
                    selected["version"] = meta["Version"]
                    _validate(home, selected, work)
                    if not active:
                        _setup(home, dry_run=False, check=False)
                        _prepare_entry(home, selected, staged, work, pending)
            _check_state(home, config, runtime, bootstrap=bootstrap)
            _activate(home, pointer, selected, active, pending)
            return _report(home, selected, active, True)
    except GovernanceError:
        raise
    except (OSError, BadZipFile, ValueError, KeyError, TypeError) as exc:
        raise GovernanceError("installation_failed", "Check package, permissions and local layout. "
                              "No state was migrated or restored.") from exc


def _report(home: Path, active: dict, previous: dict | None, changed: bool) -> dict:
    return {"status": "passed", "active": active, "previous": previous,
            "executable": str(home / "entry" / _COMMAND),
            "config": str(home / "config" / "config.toml"),
            "changed": changed, "guidance": _RESTART if changed else "Selection unchanged."}
