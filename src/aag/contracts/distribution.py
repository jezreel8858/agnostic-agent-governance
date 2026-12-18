"""Package identity. Source checkouts can also run without an installed wheel."""

import hashlib
import json
import re
import stat
import sys
import tomllib
from importlib import metadata
from importlib.resources import files
from pathlib import Path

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


def identity() -> dict:
    entry = Path(sys.argv[0]).absolute()
    command = entry if entry.name.lower() in {"aag", "aag.exe"} and entry.is_file() else sys.executable
    return {"distribution": NAME, "version": VERSION, "python": sys.version.split()[0],
            "interpreter": sys.executable, "prefix": sys.prefix,
            "executable": str(standalone_entry() or command)}
