"""Compare bounded, trusted projection paths without executing received content."""

import os
import stat
from pathlib import Path

from aag.domain.errors import GovernanceError

_METADATA = {"bundle-manifest.json", "compatibility.json", "BUNDLE.md"}


def redirected(path: Path) -> bool:
    if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
        return True
    try:
        attributes = getattr(path.lstat(), "st_file_attributes", 0)
    except (FileNotFoundError, NotADirectoryError):
        return False
    # Windows junctions and other reparse points are not necessarily symlinks.
    return bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def file_state(path: Path, expected: bytes) -> str:
    for current in reversed(path.parents):
        if redirected(current) or (current.exists() and not current.is_dir()):
            return "unsafe"
    if redirected(path):
        return "unsafe"
    if not path.exists():
        return "missing"
    if not path.is_file() or path.stat().st_nlink != 1:
        return "unsafe"
    with path.open("rb") as stream:
        return "identical" if stream.read(len(expected) + 1) == expected else "modified"


def check_inventory(root: Path, files: dict, skills_root: str) -> None:
    """Check only known parent directories after all expected paths passed preflight."""
    expected: dict[Path, set[str]] = {}
    for name in files:
        path = Path(name)
        for parent in path.parents:
            expected.setdefault(parent, set()).add(path.name)
            path = parent
    for parent, allowed in expected.items():
        directory = root / parent
        if not directory.exists():
            continue
        if redirected(directory) or not directory.is_dir():
            raise GovernanceError("host_bundle_unsafe", "Use a direct bundle directory")
        with os.scandir(directory) as entries:
            if any(item.name not in allowed for item in entries):
                code = ("skill_bundle_conflict" if parent.is_relative_to(skills_root)
                        else "host_bundle_unexpected")
                raise GovernanceError(code, "Unexpected bundle resource. Prepare a new external bundle.")


def inspect_bundle(root: Path, target: str, files: dict[str, str], skills_root: str,
                   destination: Path | None) -> dict:
    """A received manifest is just another expected file. It cannot nominate paths."""
    for name, text in sorted(files.items()):
        state = file_state(root / name, text.encode("utf-8"))
        if state != "identical":
            raise GovernanceError("host_bundle_" + state,
                                  f"Expected resource is {state}: {name}. Check rendering options.")
    check_inventory(root, files, skills_root)
    result = {"schema_version": "1", "target": target, "status": "verified",
              "checked_files": len(files)}
    if destination is None:
        return result

    # An installation may have unrelated skills, credentials and project files.
    # Don't enumerate it, read extra files or publish their names or contents.
    installed = destination.expanduser().absolute()
    changes = []
    for name in sorted(files.keys() - _METADATA):
        state = file_state(installed / name, files[name].encode("utf-8"))
        if state == "unsafe":
            raise GovernanceError("host_destination_unsafe", "Use direct, regular destination files")
        if state != "identical":
            changes.append({"path": name, "state": state})
    return {**result, "status": "differences" if changes else "identical",
            "differences": changes,
            "guidance": "Review only these projected paths. Merge manually and keep local customizations."}
