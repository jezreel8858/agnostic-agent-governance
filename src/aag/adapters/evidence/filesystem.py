"""Bounded file observations. These checks are not an operating-system sandbox."""

from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path

from aag.domain.errors import GovernanceError
from aag.domain.scope import validate_relative_target

MAX_FILE_BYTES = 1_048_576


def workspace_root(workspace: Path) -> Path:
    try:
        root = workspace.expanduser().resolve(strict=True)
    except OSError as exc:
        raise GovernanceError("workspace_unavailable", str(exc)) from exc
    if not root.is_dir():
        raise GovernanceError("workspace_unavailable", "Workspace must be a directory")
    return root


def confined_path(root: Path, relative: str, *, allow_missing: bool = False) -> Path:
    """Reject traversal and existing links/reparse points before a file operation.

    The local executor trusts directory ownership. A hostile process renaming
    parents concurrently requires an external isolation boundary.
    """
    logical = validate_relative_target(relative)
    current = root
    parts = logical.split("/")
    for index, part in enumerate(parts):
        current = current / part
        try:
            info = current.lstat()
        except FileNotFoundError:
            if allow_missing and index == len(parts) - 1:
                return current
            raise GovernanceError("target_missing", relative) from None
        except OSError as exc:
            raise GovernanceError("target_unavailable", f"{relative}: {exc}") from exc
        reparse = getattr(info, "st_file_attributes", 0) & getattr(
            stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0
        )
        if stat.S_ISLNK(info.st_mode) or reparse:
            raise GovernanceError("target_link_rejected", relative)
        if index < len(parts) - 1 and not stat.S_ISDIR(info.st_mode):
            raise GovernanceError("invalid_target_parent", relative)
    if not stat.S_ISREG(info.st_mode):
        raise GovernanceError("target_not_regular", relative)
    if not current.resolve().is_relative_to(root):
        raise GovernanceError("target_outside_workspace", relative)
    return current


def file_present(path: Path) -> bool:
    """Only a missing file can supply an absent preimage. Propagate other stat failures."""
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise GovernanceError("target_unavailable", path.name) from exc
    return True


def read_bounded(path: Path) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        descriptor = os.open(path, flags)
        with os.fdopen(descriptor, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise GovernanceError("target_not_regular", str(path))
            content = stream.read(MAX_FILE_BYTES + 1)
    except OSError as exc:
        raise GovernanceError("target_unavailable", f"{path.name}: {exc}") from exc
    if len(content) > MAX_FILE_BYTES:
        raise GovernanceError("target_too_large", f"Maximum file size is {MAX_FILE_BYTES} bytes")
    return content


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def observe(root: Path, targets: tuple[str, ...], *, include_content: bool = False) -> list[dict]:
    evidence = []
    remaining = 131_072
    for relative in targets:
        path = confined_path(root, relative)
        content = read_bounded(path)
        item = {"path": relative, "sha256": sha256(content), "bytes": len(content)}
        if include_content:
            try:
                content.decode("utf-8")
                excerpt = content[:min(16_384, remaining)]
                item["content"] = excerpt.decode("utf-8", errors="replace")
                item["content_truncated"] = len(excerpt) < len(content)
                remaining -= len(excerpt)
            except UnicodeDecodeError:
                item["content"] = None
                item["encoding"] = "binary"
        evidence.append(item)
    return evidence
