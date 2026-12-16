"""Operator-owned registrations. Never discover workspaces by scanning directories."""

from __future__ import annotations

import os
import re
import stat
from pathlib import Path

from aag.adapters.storage.paths import (
    config_location,
    directory_id,
    portable_path,
    read_settings,
    runtime_paths,
)
from aag.adapters.storage.sqlite import inspect_database
from aag.domain.errors import GovernanceError

_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")


def _names(table: object) -> None:
    if (not isinstance(table, dict) or not all(_NAME.fullmatch(name) for name in table)
            or len({name.casefold() for name in table}) != len(table)):
        raise GovernanceError("invalid_ecosystem", "Expected distinct portable identifiers")


def _stamp(path: Path) -> tuple:
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
        raise GovernanceError("invalid_local_config", "Use a regular operator file without hard links")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _location(base: Path, value: str) -> Path:
    if (not isinstance(value, str) or not value.strip() or any(c in value for c in "*?\x00")
            or len(value) > 4096):
        raise GovernanceError("invalid_project_path", "Expected one explicit workspace path")
    path = Path(value)
    if not path.is_absolute():
        if path.drive or path.root:
            raise GovernanceError("invalid_project_path", "Ambiguous drive-relative path")
        path = base / path
    return path


def _root(path: Path) -> Path:
    normalized = Path(os.path.abspath(path))
    try:
        resolved = path.resolve()
    except (OSError, RuntimeError):
        # Keep an offline registration visible, never route to an unchecked destination.
        return normalized
    if resolved != normalized:
        raise GovernanceError("project_redirected", "Register the canonical workspace directly")
    return resolved


def direct_entry(path: Path) -> os.stat_result | None:
    if path.resolve() != path:
        raise GovernanceError("project_redirected", "Redirected workspace or runtime path")
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (stat.S_ISREG(info.st_mode) and info.st_nlink > 1)):
        raise GovernanceError("project_redirected", "Linked workspace or runtime path")
    return info


class Registry:
    """Bind one configuration snapshot. Changes require an explicit restart."""

    def __init__(self, ecosystem_id: str, runtime_dir: Path | None, config_file: Path | None):
        self.config = config_file.expanduser().absolute() if config_file is not None else None
        self.runtime = runtime_dir.expanduser().absolute() if runtime_dir is not None else None
        config = config_location(self.config, os.environ).resolve()
        try:
            self.stamp = _stamp(config)
        except OSError as exc:
            raise GovernanceError("invalid_local_config", "Ecosystem requires a local TOML file") from exc
        settings = read_settings(config)
        self.settings = settings
        self.configured = settings.get("runtime_dir")
        self.paths = runtime_paths(self.runtime, config, self.configured, os.environ)
        groups = settings.get("ecosystems", {})
        _names(groups)
        if not _NAME.fullmatch(ecosystem_id) or ecosystem_id not in groups:
            raise GovernanceError("unknown_ecosystem", "Select a registered ecosystem")
        group = groups[ecosystem_id]
        if not isinstance(group, dict) or set(group) != {"projects"}:
            raise GovernanceError("invalid_ecosystem", "Expected a projects table")
        projects = group["projects"]
        _names(projects)
        if not 1 <= len(projects) <= 64:
            raise GovernanceError("invalid_ecosystem", "Register between 1 and 64 projects")
        self.roots: dict[str, Path] = {}
        self._locations: dict[str, Path] = {}
        self._destinations: set[Path] = set()
        self.identities: dict[str, str | None] = {}
        for alias, value in projects.items():
            self._locations[alias] = _location(config.parent, value)
            root = _root(self._locations[alias])
            key = portable_path(root)
            try:
                info = root.stat()
            except OSError:
                self.identities[alias] = None
            else:
                identity = directory_id(info)
                if identity is not None and identity in self.identities.values():
                    raise GovernanceError("overlapping_projects", "Duplicate workspace identity")
                self.identities[alias] = identity
            if any(key.is_relative_to(other) or other.is_relative_to(key) for other in self._destinations):
                raise GovernanceError("overlapping_projects", "Register disjoint workspaces")
            self._destinations.add(key)
            self.roots[alias] = root
        self.check()
        self.require_external(config)
        for path in self._directories():
            self.require_external(path)

    def require_external(self, path: Path) -> None:
        resolved = portable_path(path.resolve())
        if any(resolved.is_relative_to(root) or root.is_relative_to(resolved)
               for root in self._destinations):
            raise GovernanceError("ecosystem_path_overlap", "Use a path outside registered workspaces")

    def _directories(self) -> tuple[Path, ...]:
        return self.paths.state, self.paths.cache, self.paths.temporary, self.paths.logs

    def check(self) -> None:
        try:
            config = config_location(self.config, os.environ).resolve()
            if (_stamp(config) != self.stamp or config != self.paths.config_file
                    or runtime_paths(self.runtime, config, self.configured, os.environ) != self.paths):
                raise GovernanceError("ecosystem_changed", "Configuration changed; restart and rediscover")
            for path in self._directories():
                direct_entry(path)
        except (OSError, RuntimeError) as exc:
            raise GovernanceError("ecosystem_changed", "Recheck operator configuration and runtime") from exc

    def check_project(self, alias: str, database: Path) -> int | None:
        root = self.roots[alias]
        try:
            if self._locations[alias] != root and self._locations[alias].resolve(strict=True) != root:
                raise GovernanceError("project_redirected", "Registered path no longer matches the workspace")
            info = direct_entry(root)
            if info is None or not stat.S_ISDIR(info.st_mode):
                raise GovernanceError("workspace_unavailable", "Workspace directory unavailable")
            identity = directory_id(info)
            if identity is None:
                raise GovernanceError("workspace_identity_unavailable", "No usable workspace directory ID")
            if self.identities[alias] != identity:
                raise GovernanceError("project_redirected", "Workspace directory changed; restart and rediscover")
            direct_entry(database.parent)
            direct_entry(database)
            direct_entry(database.with_suffix(".sqlite3.lock"))
            return inspect_database(database, root)
        except (OSError, RuntimeError) as exc:
            raise GovernanceError("workspace_unavailable", "Cannot validate project paths") from exc
