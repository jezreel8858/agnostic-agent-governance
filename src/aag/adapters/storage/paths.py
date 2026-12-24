"""Resolve machine-local paths once, without silent permission fallbacks."""

from __future__ import annotations

import os
import re
import stat
import tempfile
import tomllib
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from aag.domain.errors import GovernanceError


def portable_path(path: Path) -> Path:
    # Cover aliases on case-insensitive volumes, including decomposed Unicode.
    return Path(unicodedata.normalize("NFC", str(path)).casefold())


def directory_id(info: os.stat_result) -> str | None:
    # Keep the full file index, which can exceed SQLite's signed 64-bit integers.
    return f"{info.st_dev}:{info.st_ino}" if info.st_ino else None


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


def private_path(path: Path) -> Path:
    """Check just this destination and its ancestors, including untracked worktrees."""
    code = "private_path_in_workspace"
    direct(path, missing_ok=True)
    if (not path.is_absolute() or path.resolve() != path
            or any(part.casefold() == ".git" for part in path.parts)):
        raise GovernanceError(code, "Select a direct absolute private location outside projects")
    for parent in (path, *path.parents):
        try:
            if not parent.is_dir():
                continue
            if (os.path.lexists(parent / ".git")
                    or os.path.lexists(parent / ".aag") and direct(parent / ".aag")
                    and any(os.path.lexists(parent / ".aag" / marker)
                            for marker in ("project.yaml", "workspace.yaml"))):
                raise GovernanceError(code, "Choose a private location outside all checkouts and AAG projects")
        except OSError as exc:
            raise GovernanceError(code, "Cannot verify private location") from exc
    return path


@dataclass(frozen=True)
class RuntimePaths:
    state: Path
    cache: Path
    temporary: Path
    logs: Path
    source: str
    config_file: Path
    config_selected: bool

    def launch_options(self) -> dict[str, Path | None]:
        """Carry overrides to a fresh process. Leave TOML-relative paths and platform defaults intact."""
        return {
            "runtime_dir": self.state.parent if self.source in {"argument", "environment"} else None,
            "config_file": self.config_file if self.config_selected else None,
        }

    def to_dict(self) -> dict:
        return {
            "state": str(self.state), "cache": str(self.cache),
            "temporary": str(self.temporary), "logs": str(self.logs),
            "source": self.source, "config_file": str(self.config_file),
        }

    def ensure(self) -> None:
        try:
            for path in (self.state, self.cache, self.temporary, self.logs):
                private_path(path)
        except GovernanceError as exc:
            if exc.code == "private_path_in_workspace":
                raise
            raise GovernanceError("runtime_path_unavailable", "Check runtime paths and permissions") from exc
        try:
            for path in (self.state, self.cache, self.temporary, self.logs):
                path.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise GovernanceError("runtime_path_unavailable", str(exc)) from exc

    def probe(self) -> dict:
        self.ensure()
        checked = []
        for directory in (self.state, self.cache, self.temporary, self.logs):
            try:
                with tempfile.TemporaryDirectory(prefix="aag-probe-", dir=directory) as tmp:
                    original = Path(tmp) / "probe"
                    renamed = Path(tmp) / "renamed"
                    original.write_bytes(b"aag")
                    original.replace(renamed)
                    if renamed.read_bytes() != b"aag":
                        raise OSError("probe readback differs")
                    renamed.unlink()
                checked.append(str(directory))
            except OSError as exc:
                raise GovernanceError("runtime_probe_failed", f"{directory}: {exc}") from exc
        return {"status": "passed", "checked": checked}


def _absolute_environment(value: str, variable: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise GovernanceError("relative_environment_path", f"{variable} must be absolute")
    return path


def resolve_paths(
    runtime_dir: Path | None = None,
    config_file: Path | None = None,
    environment: Mapping[str, str] | None = None,
) -> RuntimePaths:
    env = os.environ if environment is None else environment
    explicit_config = config_file is not None or bool(env.get("AAG_CONFIG_FILE"))
    config = config_location(config_file, env).resolve()
    selected = explicit_config or config.exists()
    values = read_settings(config) if selected else {}
    return runtime_paths(runtime_dir, config, values.get("runtime_dir"), env, config_selected=selected)


def config_location(config_file: Path | None, env: Mapping[str, str]) -> Path:
    if config_file is not None:
        return config_file.expanduser().absolute()
    if env.get("AAG_CONFIG_FILE"):
        return _absolute_environment(env["AAG_CONFIG_FILE"], "AAG_CONFIG_FILE")
    from platformdirs import user_config_path

    return user_config_path("agnostic-agent-governance", appauthor=False) / "config.toml"


def read_settings(config: Path) -> dict:
    try:
        with config.open("rb") as stream:
            raw = stream.read(1_048_577)
    except FileNotFoundError as exc:
        raise GovernanceError("invalid_local_config", "File missing. Check --config or AAG_CONFIG_FILE") from exc
    except OSError as exc:
        raise GovernanceError("invalid_local_config", "Cannot open file. Check read permissions") from exc
    return parse_settings(raw)


def parse_settings(raw: bytes) -> dict:
    from aag.contracts.capabilities import groups

    if len(raw) > 1_048_576:
        raise GovernanceError("invalid_local_config", "Local configuration exceeds 1 MiB")
    try:
        values = tomllib.loads(raw.decode("utf-8-sig"))
    except UnicodeError as exc:
        raise GovernanceError("invalid_local_config", "Save the operator file as UTF-8") from exc
    except (tomllib.TOMLDecodeError, RecursionError) as exc:
        raise GovernanceError("invalid_local_config", "Invalid TOML. Check syntax and quoting") from exc
    if set(values) - {"runtime_dir", "knowledge", "ecosystems", "mcp", "observability", "parallel", "modules", "review_confirmations"}:
        raise GovernanceError("invalid_local_config", "Unknown local configuration field")
    modules = values.get("modules", {})
    if (not isinstance(modules, dict) or modules.keys() - {"allowed"}
            or not isinstance(modules.get("allowed", []), list)
            or not all(isinstance(s, str) for s in modules.get("allowed", []))):
        raise GovernanceError("invalid_local_config", "Check modules.allowed")
    confirmations = values.get("review_confirmations", {})
    if (not isinstance(confirmations, dict) or not all(
            re.fullmatch("[0-9a-f]{64}", key) and isinstance(value, str)
            and re.fullmatch("[A-Za-z0-9_-]{1,80}", value) for key, value in confirmations.items())):
        raise GovernanceError("invalid_local_config", "Use review digests and local receipt IDs")
    parallel = values.get("parallel", {})
    if (not isinstance(parallel, dict)
            or parallel.keys() - {"allowed", "worktree_dir", "jetbrains", "lease_seconds"}
            or not isinstance(parallel.get("allowed", []), list)
            or len(parallel.get("allowed", [])) > 64
            or not all(isinstance(p, str) and Path(p).is_absolute() and "\x00" not in p
                       for p in parallel.get("allowed", []) +
                       ([parallel["worktree_dir"]] if "worktree_dir" in parallel else []))
            or type(parallel.get("lease_seconds", 1800)) is not int
            or not 30 <= parallel.get("lease_seconds", 1800) <= 86400
            or not isinstance(parallel.get("jetbrains", {}), dict)
            or ("jetbrains" in parallel and set(parallel["jetbrains"]) != {"url"})):
        raise GovernanceError("invalid_local_config", "Check parallel paths, lease and discovery settings")
    if "runtime_dir" in values and (
        not isinstance(values["runtime_dir"], str) or not values["runtime_dir"].strip()
    ):
        raise GovernanceError("invalid_local_config", "runtime_dir must be a nonempty path")
    options = values.get("observability", {})
    if (not isinstance(options, dict) or options.keys() - {"enabled", "max_bytes"}
            or type(options.get("enabled", False)) is not bool
            or type(options.get("max_bytes", 1048576)) is not int
            or not 1024 <= options.get("max_bytes", 1048576) <= 8388608):
        raise GovernanceError("invalid_local_config", "Check observability.enabled and max_bytes (1024..8388608)")
    groups(values)
    return values


def runtime_paths(runtime_dir: Path | None, config: Path, configured: str | None,
                  env: Mapping[str, str], *, config_selected: bool = True) -> RuntimePaths:
    if runtime_dir is not None:
        base, source = runtime_dir.expanduser().resolve(), "argument"
    elif env.get("AAG_RUNTIME_DIR"):
        base = _absolute_environment(env["AAG_RUNTIME_DIR"], "AAG_RUNTIME_DIR").resolve()
        source = "environment"
    elif configured:
        selected = Path(configured).expanduser()
        if not selected.is_absolute() and (selected.drive or selected.root):
            raise GovernanceError("invalid_local_config", "Ambiguous drive-relative runtime_dir")
        base = (selected if selected.is_absolute() else config.parent / selected).resolve()
        source = "local_config"
    else:
        from platformdirs import user_cache_path, user_state_path

        state = user_state_path("agnostic-agent-governance", appauthor=False)
        cache = user_cache_path("agnostic-agent-governance", appauthor=False)
        return RuntimePaths(state, cache, cache / "tmp", state / "logs", "platform", config, config_selected)
    return RuntimePaths(base / "state", base / "cache", base / "tmp", base / "logs",
                        source, config, config_selected)
