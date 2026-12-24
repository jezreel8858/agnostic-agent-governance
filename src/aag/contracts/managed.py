"""Stable kit selector. Bootstrap must not open the temporary wheel via importlib.metadata."""

import json
import re
from pathlib import Path


def managed_selector(active: dict, previous: dict | None, site: Path) -> str:
    """The stable entry loads one selected version, including its own .pth files."""
    if not re.fullmatch("[0-9a-f]{12}", active["id"]):
        raise ValueError("Invalid version directory")
    data = json.dumps({"active": active, "previous": previous}, sort_keys=True, ensure_ascii=True)
    relative = (Path("..") / "versions" / active["id"] / site).as_posix()
    return (
        f"# {data}\nimport os, site, sys; "
        f"p = os.path.abspath(os.path.join(sys.prefix, '{relative}')); "
        "p in sys.path or site.addsitedir(p)\n"
    )


def parse_selector(content: str, site: Path) -> tuple[dict, dict | None]:
    data = json.loads(content.splitlines()[0][2:])
    active, previous = data["active"], data["previous"]
    for item in [active] + ([previous] if previous else []):
        if not re.fullmatch("[0-9a-f]{12}", item["id"]) or type(item["mcp"]) is not bool:
            raise ValueError("Invalid selection")
    if content != managed_selector(active, previous, site):
        raise ValueError("Unexpected selector content")
    return active, previous
