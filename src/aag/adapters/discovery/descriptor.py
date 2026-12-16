"""A closed, portable descriptor. Neither its location nor its contents admit projects."""

from __future__ import annotations

import os
import stat
import uuid
from pathlib import Path

import yaml

from aag.adapters.evidence.filesystem import read_bounded
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError


def direct(path: Path, *, missing_ok: bool = False) -> bool:
    """Reject symlinks, reparse points, hardlinked files and ambiguous ancestors."""
    for current in (*reversed(path.parents), path):
        try:
            info = current.lstat()
        except FileNotFoundError:
            if missing_ok:
                return False
            raise GovernanceError("discovery_path_missing", "Path unavailable") from None
        except OSError as exc:
            raise GovernanceError("discovery_path_unavailable", "Cannot inspect path") from exc
        if (stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                or not stat.S_ISDIR(info.st_mode) and
                (current != path or not stat.S_ISREG(info.st_mode) or info.st_nlink > 1)):
            raise GovernanceError("discovery_link_rejected", "Use canonical, unlinked local paths")
    return True


def _location(anchor: Path, descriptor: Path | None) -> Path:
    direct(anchor)
    if not anchor.is_dir() or anchor.parent == anchor:
        raise GovernanceError("invalid_workspace_anchor", "Select one local project root")
    if descriptor is None:
        return anchor / ".aag" / "workspace.yaml"
    target = Path(os.path.abspath(descriptor))
    if target.is_relative_to(anchor):
        raise GovernanceError("invalid_workspace_descriptor", "Use an external descriptor")
    return target


def read_workspace(anchor: Path, *, descriptor: Path | None = None) -> dict:
    path = _location(Path(os.path.abspath(anchor)), descriptor)
    if not direct(path, missing_ok=True):
        raise GovernanceError("workspace_setup_required", "Run workspace setup for this anchor")
    raw = read_bounded(path)
    try:
        # The descriptor is a single flat mapping. Reject duplicate keys, merges and aliases.
        if len(raw) > 4096 or any(isinstance(token, yaml.tokens.AliasToken) for token in yaml.scan(raw)):
            raise ValueError
        node = yaml.compose(raw, Loader=yaml.SafeLoader)
        data = yaml.safe_load(raw)
        if not isinstance(data, dict) or len(data) != len(node.value):
            raise ValueError
    except (yaml.YAMLError, RecursionError, UnicodeError, ValueError) as exc:
        raise GovernanceError("invalid_workspace_descriptor", "Invalid workspace YAML") from exc
    validate("workspace", data)
    return data


def setup(anchor: Path, *, descriptor: Path | None = None, dry_run: bool = False,
          preview_id: str | None = None) -> dict:
    anchor = Path(os.path.abspath(anchor))
    target = _location(anchor, descriptor)
    result = {"descriptor": str(target), "status": "unchanged", "diff": ""}
    if not direct(target, missing_ok=True):
        data = {"schema_version": "1", "workspace_id": (preview_id if dry_run and preview_id
                                                       else "wsp-" + uuid.uuid4().hex),
                "anchor": ".", "discovery": "ide"}
        validate("workspace", data)
        content = yaml.safe_dump(data, sort_keys=False)
        diff = "".join("+" + line for line in content.splitlines(keepends=True))
        if dry_run:
            return {**result, "workspace_id": data["workspace_id"], "status": "would_create", "diff": diff}
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(content)
            result.update(status="created", diff=diff)
        except FileExistsError:
            # A concurrent setup won. Validate its descriptor just like an existing one.
            pass
        except OSError as exc:
            raise GovernanceError("workspace_setup_failed", "Choose a writable external descriptor") from exc
    data = read_workspace(anchor, descriptor=descriptor)
    return {**result, "workspace_id": data["workspace_id"]}
