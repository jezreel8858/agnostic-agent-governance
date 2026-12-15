"""Package identity. Source checkouts can also run without an installed wheel."""

import sys
import tomllib
from importlib import metadata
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


def identity() -> dict:
    entry = Path(sys.argv[0]).absolute()
    return {"distribution": NAME, "version": VERSION, "python": sys.version.split()[0],
            "interpreter": sys.executable, "prefix": sys.prefix,
            "executable": str(entry) if entry.name.lower() in {"aag", "aag.exe"} and entry.is_file()
            else sys.executable}
