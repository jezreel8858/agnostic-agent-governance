"""Resolve machine-local paths once, without silent permission fallbacks."""

from __future__ import annotations

import os
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

from platformdirs import user_cache_path, user_config_path, user_state_path

from aag.domain.errors import GovernanceError


def directory_id(info: os.stat_result) -> str | None:
    # Keep the full file index, which can exceed SQLite's signed 64-bit integers.
    return f"{info.st_dev}:{info.st_ino}" if info.st_ino else None


@dataclass(frozen=True)
class RuntimePaths:
    state: Path
    cache: Path
    temporary: Path
    logs: Path
    source: str
    config_file: Path

    def to_dict(self) -> dict:
        return {
            "state": str(self.state), "cache": str(self.cache),
            "temporary": str(self.temporary), "logs": str(self.logs),
            "source": self.source, "config_file": str(self.config_file),
        }

    def ensure(self) -> None:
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
    values = read_settings(config) if config.exists() or explicit_config else {}
    return runtime_paths(runtime_dir, config, values.get("runtime_dir"), env)


def config_location(config_file: Path | None, env: Mapping[str, str]) -> Path:
    if config_file is not None:
        return config_file.expanduser().absolute()
    if env.get("AAG_CONFIG_FILE"):
        return _absolute_environment(env["AAG_CONFIG_FILE"], "AAG_CONFIG_FILE")
    return user_config_path("agnostic-agent-governance", appauthor=False) / "config.toml"


def read_settings(config: Path) -> dict:
    try:
        values = tomllib.loads(config.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        raise GovernanceError("invalid_local_config", "Cannot read local TOML configuration") from exc
    if set(values) - {"runtime_dir", "knowledge", "ecosystems"}:
        raise GovernanceError("invalid_local_config", "Unknown local configuration field")
    if "runtime_dir" in values and (
        not isinstance(values["runtime_dir"], str) or not values["runtime_dir"].strip()
    ):
        raise GovernanceError("invalid_local_config", "runtime_dir must be a nonempty path")
    return values


def runtime_paths(runtime_dir: Path | None, config: Path, configured: str | None,
                  env: Mapping[str, str]) -> RuntimePaths:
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
        state = user_state_path("agnostic-agent-governance", appauthor=False)
        cache = user_cache_path("agnostic-agent-governance", appauthor=False)
        return RuntimePaths(state, cache, cache / "tmp", state / "logs", "platform", config)
    return RuntimePaths(base / "state", base / "cache", base / "tmp", base / "logs", source, config)
