"""Data-only acquisitions and reproducible identities for external guidance."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from .errors import GovernanceError
from .serialization import canonical_digest
from .skill_paths import MAX_ENTRIES, MAX_RESOURCE_BYTES, MAX_SNAPSHOT_BYTES, check_path

POLICY_VERSION = "1"


@dataclass(frozen=True)
class Resource:
    path: str
    data: bytes | None
    size: int
    oid: str = ""
    kind: str = "text"


def check_digest(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise GovernanceError("invalid_skill_digest", "Supply an exact lowercase SHA-256")


def inventory(resources: list[Resource]) -> tuple[list[dict], dict[str, bytes]]:
    """Excluded objects contribute metadata only. Never interpret paths as destinations."""
    if not 1 <= len(resources) <= MAX_ENTRIES or sum(r.size for r in resources) > MAX_SNAPSHOT_BYTES:
        raise GovernanceError("skill_snapshot_limit", "Snapshot exceeds acquisition budget")
    names = set()
    rows, files = [], {}
    for item in sorted(resources, key=lambda r: r.path):
        check_path(item.path)
        key = item.path.casefold()
        if key in names or item.size < 0:
            raise GovernanceError("invalid_skill_resource", "Ambiguous resource or invalid size")
        names.add(key)
        row = {"path": item.path, "kind": item.kind, "size": item.size, "oid": item.oid}
        if item.data is not None:
            data = item.data
            if item.kind != "text" or item.size != len(data) or len(data) > MAX_RESOURCE_BYTES:
                raise GovernanceError("invalid_skill_resource", item.path)
            if item.oid:
                blob = f"blob {len(data)}\0".encode() + data
                if hashlib.sha1(blob, usedforsecurity=False).hexdigest() != item.oid:
                    raise GovernanceError("skill_object_mismatch", item.path)
            try:
                data.decode("utf-8")
            except UnicodeError as exc:
                raise GovernanceError("invalid_skill_text", item.path) from exc
            row["sha256"] = hashlib.sha256(data).hexdigest()
            files[item.path] = data
        elif item.kind != "excluded":
            raise GovernanceError("missing_skill_resource", item.path)
        rows.append(row)
    if "SKILL.md" not in files:
        raise GovernanceError("missing_skill", "The selection must contain SKILL.md")
    return rows, files


def resource_digest(rows: list[dict]) -> str:
    return canonical_digest({"resources": rows})


def resources_for(files: dict[str, bytes]) -> list[Resource]:
    return [Resource(name, data, len(data)) for name, data in files.items()]


def check_text(value: str, limit: int) -> None:
    if not isinstance(value, str) or not value.strip() or len(value) > limit or not value.isprintable():
        raise GovernanceError("invalid_skill_metadata", "Expected bounded printable text")


def risk_keys(original: list[dict], final: list[dict]) -> set[str]:
    return {
        f"{stage}/{item['code']}"
        for stage, findings in (("source", original), ("final", final))
        for item in findings if item["severity"] != "info"
    }
