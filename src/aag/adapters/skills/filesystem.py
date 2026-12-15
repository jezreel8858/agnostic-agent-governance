"""Bounded, offline reads of one explicitly selected local skill directory."""

import os
import stat
from dataclasses import dataclass
from pathlib import Path

from aag.adapters.evidence.filesystem import confined_path, read_bounded
from aag.domain.errors import GovernanceError
from aag.domain.skill_paths import MAX_RESOURCE_BYTES, SnapshotLimits, check_path, text_resource
from aag.domain.skills import Resource


def _inspect(path: Path) -> os.stat_result:
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode))
            or (stat.S_ISREG(info.st_mode) and info.st_nlink != 1)):
        raise GovernanceError("invalid_skill_source", "Links and special files are not supported.")
    return info


def _scan(root: Path, directory: Path, limits: SnapshotLimits, resources: list[Resource]) -> None:
    # The operator controls the parent directories. This is not a sandbox against
    # a concurrent local writer replacing parents between checks.
    before = _inspect(directory)
    with os.scandir(directory) as entries:
        for entry in entries:
            path = Path(entry.path)
            name = path.relative_to(root).as_posix()
            check_path(name)
            info = _inspect(path)
            if stat.S_ISDIR(info.st_mode):
                limits.include(name)
                _scan(root, path, limits, resources)
                continue
            size = info.st_size
            limits.include(name, size)
            if not text_resource(name) or info.st_mode & 0o111:
                resources.append(Resource(name, None, size, kind="excluded"))
                continue
            if size > MAX_RESOURCE_BYTES:
                raise GovernanceError("skill_snapshot_limit", "Text resource exceeds 64 KiB.")
            data = read_bounded(confined_path(root, name))
            after = _inspect(path)
            if (len(data) != size or not os.path.samestat(info, after)
                    or info.st_mtime_ns != after.st_mtime_ns):
                raise GovernanceError("skill_source_changed", "Source changed during acquisition.")
            resources.append(Resource(name, data, size))
    after = _inspect(directory)
    if not os.path.samestat(before, after) or before.st_mtime_ns != after.st_mtime_ns:
        raise GovernanceError("skill_source_changed", "Directory changed during acquisition.")


@dataclass(frozen=True)
class FilesystemSource:
    root: Path

    def resolve(self) -> dict:
        try:
            path = self.root.expanduser()
            if (path.drive.startswith("\\") or ((path.drive or path.root) and not path.is_absolute())
                    or ".." in path.parts or "\x00" in str(path)):
                raise GovernanceError("invalid_skill_source", "Choose a direct local directory.")
            root = path.absolute()
            # Reject redirected ancestors before probing a nested path through them.
            for part in (*reversed(root.parents), root):
                if not stat.S_ISDIR(_inspect(part).st_mode):
                    raise GovernanceError("invalid_skill_source", "Choose a direct local directory.")
            if root.resolve(strict=True) != root:
                raise GovernanceError("invalid_skill_source", "Choose a direct local directory.")
        except (OSError, RuntimeError) as exc:
            raise GovernanceError("invalid_skill_source", "Cannot open source directory.") from exc
        return {"kind": "filesystem", "origin": str(root), "revision": "local", "path": "."}

    def fetch(self, resolved: dict) -> list[Resource]:
        if resolved != self.resolve():
            raise GovernanceError("skill_source_changed", "Local origin changed.")
        resources: list[Resource] = []
        root = Path(resolved["origin"])
        try:
            _scan(root, root, SnapshotLimits(), resources)
        except OSError as exc:
            raise GovernanceError("invalid_skill_source", "Cannot read local source.") from exc
        return sorted(resources, key=lambda item: item.path)
