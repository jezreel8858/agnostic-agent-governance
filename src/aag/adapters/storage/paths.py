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
    return path.resolve()


def resolve_paths(
    runtime_dir: Path | None = None,
    config_file: Path | None = None,
    environment: Mapping[str, str] | None = None,
) -> RuntimePaths:
    env = os.environ if environment is None else environment
    explicit_config = config_file is not None or bool(env.get("AAG_CONFIG_FILE"))
    if config_file is not None:
        config = config_file.expanduser().resolve()
    elif env.get("AAG_CONFIG_FILE"):
        config = _absolute_environment(env["AAG_CONFIG_FILE"], "AAG_CONFIG_FILE")
    else:
        config = user_config_path("agnostic-agent-governance", appauthor=False) / "config.toml"
    values: dict = {}
    if config.exists() or explicit_config:
        try:
            values = tomllib.loads(config.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise GovernanceError("invalid_local_config", f"{config}: {exc}") from exc
        if set(values) - {"runtime_dir", "knowledge"}:
            raise GovernanceError("invalid_local_config", "Only runtime_dir and knowledge are supported")
        if "knowledge" in values and not isinstance(values["knowledge"], dict):
            raise GovernanceError("invalid_local_config", "knowledge must be a table")
        if "runtime_dir" in values and (
            not isinstance(values["runtime_dir"], str) or not values["runtime_dir"].strip()
        ):
            raise GovernanceError("invalid_local_config", "runtime_dir must be a nonempty path")
    if runtime_dir is not None:
        base, source = runtime_dir.expanduser().resolve(), "argument"
    elif env.get("AAG_RUNTIME_DIR"):
        base = _absolute_environment(env["AAG_RUNTIME_DIR"], "AAG_RUNTIME_DIR")
        source = "environment"
    elif values.get("runtime_dir"):
        selected = Path(values["runtime_dir"]).expanduser()
        base = (selected if selected.is_absolute() else config.parent / selected).resolve()
        source = "local_config"
    else:
        state = user_state_path("agnostic-agent-governance", appauthor=False)
        cache = user_cache_path("agnostic-agent-governance", appauthor=False)
        return RuntimePaths(state, cache, cache / "tmp", state / "logs", "platform", config)
    return RuntimePaths(base / "state", base / "cache", base / "tmp", base / "logs", source, config)
