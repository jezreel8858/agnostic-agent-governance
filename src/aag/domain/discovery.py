"""Stable, non-authoritative names and exact batch selection for IDE inventories."""

from __future__ import annotations

import re

from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest

_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")


def project_aliases(known: dict[str, str], requests: dict[str, tuple[str, str | None]]) -> dict[str, str]:
    """Explicit names must be unique. Generate deterministic suffixes only for implicit names."""
    taken: dict[str, str] = {}
    aliases: dict[str, str] = {}

    def claim(path: str, name: str) -> None:
        if (not _NAME.fullmatch(name) or aliases.get(path, name) != name
                or taken.get(name.casefold(), path) != path):
            raise GovernanceError("workspace_alias_conflict", "Use unique portable aliases without remapping")
        taken[name.casefold()] = path
        aliases[path] = name

    for name, path in known.items():
        claim(path, name)
    for path, (_, explicit) in requests.items():
        if explicit is not None:
            claim(path, explicit)
    for path in sorted(requests):
        if path in aliases:
            continue
        name = re.sub(r"[^A-Za-z0-9_-]", "-", requests[path][0])[:64]
        if not _NAME.fullmatch(name):
            name = ("project-" + name)[:64]
        if name.casefold() in taken:
            name = name[:51] + "-" + canonical_digest({"path": path})[:12]
        claim(path, name)
    return aliases


def admission_digest(workspace_id: str, anchor: str, source: str, rows: list[dict],
                     context: dict | None) -> str | None:
    """Bind an operator's selection to exact physical projects and observed manifests."""
    fields = ("path", "alias", "workspace_id", "repository_id", "project_id", "manifest_digest")
    batch = [{key: item[key] for key in fields} for item in rows if item["status"] == "needs_admission"]
    if not batch:
        return None
    return canonical_digest({"workspace_id": workspace_id, "anchor": anchor, "source": source,
                             "context": context,
                             "batch": sorted(batch, key=lambda item: item["path"])})
