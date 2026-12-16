"""Inspect and remove only intact environments created by the managed installer."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import sys
from importlib.util import source_from_cache
from pathlib import Path

from aag.domain.errors import GovernanceError

_RECEIPT = ".aag-owner"


def _unsafe() -> GovernanceError:
    return GovernanceError("installation_conflict", "Unverified, modified or redirected environment. "
                           "Preserve the files and inspect ownership before manual recovery.")


def _check(path: Path) -> bool:
    info = path.lstat()
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise _unsafe()
    if stat.S_ISDIR(info.st_mode):
        return True
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise _unsafe()
    return False


def _cache_file(path: Path) -> bool:
    if path.parent.name != "__pycache__" or path.suffix != ".pyc":
        return False
    try:
        source = Path(source_from_cache(str(path)))
        return path.name.startswith(f"{source.stem}.{sys.implementation.cache_tag}.") and not _check(source)
    except (ValueError, FileNotFoundError):
        return False


def _inventory(root: Path, pointer: Path | None) -> tuple[str, list[Path]]:
    """No paths are supplied by the receipt. Enumerate an installer-owned venv only."""
    if not _check(root) or root.resolve() != root or _check(root / "pyvenv.cfg"):
        raise _unsafe()
    info = root.stat()
    # Bind to the actual directory, not a copy of an environment or its marker.
    digest = hashlib.sha256(json.dumps([str(root), info.st_dev, info.st_ino]).encode())
    entries = []

    def visit(directory: Path) -> None:
        for item in sorted(directory.iterdir()):
            relative = item.relative_to(root).as_posix()
            if (os.name != "nt" and relative == "lib64" and item.is_symlink()
                    and os.readlink(item) == "lib"):
                # CPython's own POSIX alias. Never traverse the link.
                value = "lib64-alias"
            elif _check(item):
                visit(item)
                if item.name == "__pycache__":
                    entries.append(item)
                    continue
                value = "directory"
            elif item == root / _RECEIPT or item == pointer:
                continue
            elif _cache_file(item):
                # Interpreter caches can be regenerated as the operator uses the CLI.
                entries.append(item)
                continue
            else:
                with item.open("rb") as stream:
                    value = hashlib.file_digest(stream, "sha256").hexdigest()
            digest.update(json.dumps([relative, value]).encode())
            entries.append(item)

    visit(root)
    return digest.hexdigest(), entries


def record_environment(root: Path, pointer: Path | None = None) -> None:
    digest, _ = _inventory(root, pointer)
    with (root / _RECEIPT).open("x", encoding="ascii") as receipt:
        receipt.write(digest)


def uninstall(home: Path, pointer: Path, selected: set[str], *, dry_run: bool) -> dict:
    versions = home / "versions"
    entry = home / "entry"
    if (not _check(versions) or _check(pointer)
            or not all(re.fullmatch("[0-9a-f]{12}", name) for name in selected)):
        raise _unsafe()
    targets = []
    for item in sorted(versions.iterdir()):
        if re.fullmatch("[0-9a-f]{12}", item.name) and _check(item):
            if item.name in selected or os.path.lexists(item / _RECEIPT):
                targets.append(item)
    if not selected.issubset(item.name for item in targets):
        raise _unsafe()
    targets.append(entry)
    if not dry_run and any(Path(sys.prefix).resolve().is_relative_to(path) for path in targets):
        raise GovernanceError("installation_busy", "Stop AAG and run uninstall from an independent Python")

    # Validate every target before removing any file. Do not recursively delete
    # a named directory, even if a new file appears after the inspection.
    inventories = {}
    for root in targets:
        receipt = root / _RECEIPT
        digest, entries = _inventory(root, pointer if root == entry else None)
        if (not receipt.exists() or _check(receipt) or receipt.stat().st_size != 64
                or receipt.read_text(encoding="ascii") != digest):
            raise _unsafe()
        inventories[root] = entries
    result = {"targets": list(map(str, targets)), "changed": not dry_run,
              "status": "planned" if dry_run else "passed",
              "guidance": "Keep configuration, runtime, repositories, backups, bundles and lock."}
    if dry_run:
        return result
    try:
        for root, entries in inventories.items():
            if root == entry:
                pointer.unlink()
            for path in entries:
                if path.parent.resolve() != path.parent:
                    raise _unsafe()
                if path.is_symlink() and path == root / "lib64" and os.name != "nt":
                    path.unlink()
                elif _check(path):
                    path.rmdir()
                else:
                    path.unlink()
            (root / _RECEIPT).unlink()
            root.rmdir()
        if not any(versions.iterdir()):
            versions.rmdir()
    except (OSError, GovernanceError) as exc:
        remaining = ", ".join(str(path) for path in targets if os.path.lexists(path))
        raise GovernanceError("uninstall_incomplete", "Stop all processes. Inspect remaining "
                              f"environments before recovery: {remaining}") from exc
    return result
