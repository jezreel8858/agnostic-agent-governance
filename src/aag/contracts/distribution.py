"""Package identity. Source checkouts can also run without an installed wheel."""

import hashlib
import json
import os
import re
import stat
import sys
import tomllib
from dataclasses import dataclass
from importlib import metadata
from importlib.resources import files
from pathlib import Path

from aag.contracts.managed import parse_selector
from aag.domain.errors import GovernanceError

NAME = "agnostic-agent-governance"


def _version() -> str:
    try:
        return metadata.version(NAME)
    except metadata.PackageNotFoundError:
        project = Path(__file__).resolve().parents[3] / "pyproject.toml"
        with project.open("rb") as stream:
            return tomllib.load(stream)["project"]["version"]


VERSION = _version()


def provenance() -> dict:
    """Report packaged claims, never infer an official build from the local Git tree."""
    resource = files("aag.contracts").joinpath("build.json")
    local = {"schema": 1, "name": NAME, "version": VERSION, "kind": "development",
             "commit": None, "tag": None}
    if not resource.is_file():
        return local
    data = json.loads(resource.read_bytes())
    if not isinstance(data, dict) or type(data.get("schema")) is not int:
        raise ValueError("Invalid build identity")
    commit = data.get("commit")
    if (not isinstance(commit, str) or not re.fullmatch("[0-9a-f]{40}", commit)
            or data != dict(local, kind="release", commit=commit, tag=f"v{VERSION}")):
        raise ValueError("Build provenance inconsistent with package metadata")
    return data


def embedded_root() -> Path | None:
    """Identify the private package layout even while proving an unactivated candidate."""
    interpreter = Path(sys.executable)
    root = interpreter.parent.parent
    if (interpreter.is_absolute() and interpreter == root / "python/python.exe"
            and Path(__file__).resolve() == root / "packages/aag/contracts/distribution.py"):
        return root
    return None


def standalone_entry() -> Path | None:
    """A local selector is evidence of installation, never proof of publisher identity."""
    root = embedded_root()
    if not root or root.parent.name != "versions" or not re.fullmatch("[0-9a-f]{32}", root.name):
        return None
    home = root.parent.parent
    receipt = home / "state/standalone.json"
    entry = home / "bin/aag.exe"
    try:
        for path in (entry, receipt):
            info = path.lstat()
            if (path.resolve(strict=True) != path or not stat.S_ISREG(info.st_mode)
                    or info.st_nlink != 1 or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                return None
        if receipt.stat().st_size > 2**21:
            return None
        data = json.loads(receipt.read_bytes())
        if (not isinstance(data, dict) or type(data.get("schema")) is not int
                or data["schema"] != 1 or data.get("active") != root.name):
            return None
        with entry.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() == data.get("launcher_sha256"):
                return entry
    except (OSError, ValueError, RecursionError):
        pass
    return None


def _regular(path: Path) -> bool:
    info = path.lstat()
    return (stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            and path.resolve(strict=True) == path)


def manager_receipt(prefix: Path) -> tuple[str | None, dict]:
    """Local ownership hints only. Public launchers require additional evidence."""
    pipx = prefix / "pipx_metadata.json"
    uv = prefix / "uv-receipt.toml"
    if pipx.is_file() and not uv.exists() and _regular(pipx) and pipx.stat().st_size <= 1_048_576:
        data = json.loads(pipx.read_bytes())
        package = data["main_package"]
        if package["package"] == NAME and {"aag", "aag.exe"}.intersection(package["apps"]):
            return "pipx", data
    if uv.is_file() and not pipx.exists() and _regular(uv) and uv.stat().st_size <= 1_048_576:
        tool = tomllib.loads(uv.read_text(encoding="utf-8"))["tool"]
        if (any(item.get("name") == NAME for item in tool["requirements"])
                and any(item.get("name") in ("aag", "aag.exe") for item in tool["entrypoints"])):
            return "uv", tool
    return None, {}


@dataclass(frozen=True)
class Invocation:
    executable: Path
    public_link: Path | None = None
    standalone: bool = False


def _loaded_from(prefix: Path) -> bool:
    site = Path("Lib/site-packages")
    package = Path(__file__).resolve(strict=True)
    pointer = prefix / site / "aag.pth"
    if prefix.name == "entry" and pointer.exists():
        if not _regular(pointer) or pointer.stat().st_size > 1_048_576:
            return False
        active, _ = parse_selector(pointer.read_text(encoding="ascii"), site)
        prefix = prefix.parent / "versions" / active["id"]
    return package == prefix / site / "aag/contracts/distribution.py"


def _public_launcher(entry: Path, physical: Path, prefix: Path) -> Invocation | None:
    manager, receipt = manager_receipt(prefix)
    if manager == "pipx":
        package = receipt["main_package"]
        directory = Path(os.environ.get("PIPX_BIN_DIR") or Path.home() / ".local/bin")
        if (entry != directory / "aag.exe" or prefix.parent.name != "venvs"
                or receipt.get("exposure_enabled") is not True
                or package.get("include_apps") is not True
                or not any(Path(item["__Path__"]) == physical for item in package["app_paths"])):
            return None
        if entry.is_symlink():
            # Only the final component may be a link. Reject chains and indirect parents.
            target = Path(os.readlink(entry).removeprefix("\\\\?\\"))
            if (entry.parent.resolve(strict=True) == entry.parent and target == physical
                    and entry.resolve(strict=True) == physical):
                return Invocation(physical, public_link=entry)
            return None
    elif manager == "uv":
        apps = [item for item in receipt["entrypoints"] if item["name"] in ("aag", "aag.exe")]
        if (len(apps) != 1 or apps[0].get("from") != NAME
                or Path(apps[0]["install-path"]) != entry):
            return None
    else:
        return None
    # uv and pipx without symlink support expose a copy. Bind both path and bytes.
    if _regular(entry) and entry.stat().st_size == physical.stat().st_size:
        with entry.open("rb") as public, physical.open("rb") as installed:
            expected = hashlib.file_digest(installed, "sha256").digest()
            if hashlib.file_digest(public, "sha256").digest() == expected:
                return Invocation(entry)
    return None


def _windows_launcher(entry: Path, interpreter: Path) -> Invocation | None:
    # The console script may strip .exe. Match the original script slot, never a user
    # argument such as --executable. A venv redirector can change orig_argv[0].
    original = sys.orig_argv
    slot = len(original) - len(sys.argv)
    candidate = entry.with_suffix(".exe")
    prefix = Path(sys.prefix)
    physical = prefix / "Scripts/aag.exe"
    if (slot < 1 or any(arg not in ("-I", "-B", "-s", "-E") for arg in original[1:slot])
            or Path(original[slot]) != candidate or not candidate.is_absolute()
            or ".." in candidate.parts or candidate.drive.startswith("\\\\")
            or interpreter not in (physical.with_name("python.exe"), prefix / "python.exe")
            or not _regular(interpreter) or not _regular(physical) or not _loaded_from(prefix)):
        return None
    if candidate == physical:
        return Invocation(physical)
    return _public_launcher(candidate, physical, prefix)


def invocation() -> Invocation:
    """Identify the running installation without searching PATH or starting a candidate."""
    interpreter = Path(sys.executable).absolute()
    if embedded_root():
        return Invocation(standalone_entry() or interpreter, standalone=True)
    entry = Path(sys.argv[0])
    if entry.name.lower() not in {"aag", "aag.exe"}:
        return Invocation(interpreter)
    if sys.platform != "win32":
        return Invocation(entry.absolute() if entry.is_file() else interpreter)
    try:
        launcher = _windows_launcher(entry, interpreter)
        if launcher:
            return launcher
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError):
        pass
    raise GovernanceError("executable_mismatch", "Cannot confirm the invoked Windows launcher")


def identity() -> dict:
    return {"distribution": NAME, "version": VERSION, "python": sys.version.split()[0],
            "interpreter": sys.executable, "prefix": sys.prefix,
            "executable": str(invocation().executable)}
