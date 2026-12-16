"""Portable paths and finite acquisition limits shared by the source adapters."""

import re

from .errors import GovernanceError
from .scope import validate_relative_target

MAX_DEPTH = 6
MAX_ENTRIES = 64
MAX_RESOURCE_BYTES = 65_536
MAX_SNAPSHOT_BYTES = 2_097_152


def check_path(path: str) -> None:
    validate_relative_target(path)
    parts = path.split("/")
    if len(parts) > MAX_DEPTH or len(path) > 240 or any(
        not re.fullmatch(r"[A-Za-z0-9._-]{1,96}", part) for part in parts
    ):
        raise GovernanceError("invalid_skill_path", "Skill paths must be short portable ASCII.")


def text_resource(path: str) -> bool:
    """Whether to acquire bytes. This does not authorize distribution."""
    name = path.rsplit("/", 1)[-1].lower()
    return name not in {"agents.md", "claude.md", "gemini.md", "copilot-instructions.md"} and (
        name.endswith(".md") or name.removesuffix(".txt") in {"license", "attribution"}
    )


class SnapshotLimits:
    """Count directories and excluded resources too, before reading their contents."""

    def __init__(self) -> None:
        self.paths: set[str] = set()
        self.remaining = MAX_SNAPSHOT_BYTES

    def include(self, path: str, size: int = 0) -> None:
        check_path(path)
        if path.lower() in self.paths:
            raise GovernanceError("skill_path_collision", "Ambiguous skill resource name.")
        self.paths.add(path.lower())
        if type(size) is not int or not 0 <= size <= self.remaining or len(self.paths) > MAX_ENTRIES:
            raise GovernanceError("skill_snapshot_limit", "Skill snapshot exceeds acquisition limits.")
        self.remaining -= size
