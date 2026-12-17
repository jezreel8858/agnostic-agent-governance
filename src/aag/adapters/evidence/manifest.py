"""Explicit, bounded input snapshots; no dependency discovery or OS isolation."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from aag.adapters.evidence.filesystem import confined_path, file_present, read_bounded, sha256


def observed_at() -> str:
    return datetime.now(timezone.utc).isoformat()


def observe_manifest(root: Path, paths: tuple[str, ...] | list[str]) -> dict:
    files = []
    for relative in sorted(set(paths)):
        path = confined_path(root, relative, allow_missing=True)
        if file_present(path):
            content = read_bounded(path)
            files.append({"path": relative, "exists": True,
                          "sha256": sha256(content), "bytes": len(content)})
        else:
            files.append({"path": relative, "exists": False, "sha256": None, "bytes": 0})
    return {"schema_version": "1", "files": files}
