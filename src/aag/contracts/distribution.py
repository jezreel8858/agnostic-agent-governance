"""Package identity. Source checkouts can also run without an installed wheel."""

import json
import re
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


def identity() -> dict:
    entry = Path(sys.argv[0]).absolute()
    return {"distribution": NAME, "version": VERSION, "python": sys.version.split()[0],
            "interpreter": sys.executable, "prefix": sys.prefix,
            "executable": str(entry) if entry.name.lower() in {"aag", "aag.exe"} and entry.is_file()
            else sys.executable}
