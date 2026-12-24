"""Portable path precedence, explicit failure and non-mutating diagnostics."""

from pathlib import Path

import pytest

from aag.adapters.storage.paths import direct, private_path, resolve_paths
from aag.domain.errors import GovernanceError


def test_argument_wins_over_environment_and_config(tmp_path):
    config = tmp_path / "config.toml"
    config.write_text('runtime_dir = "from-config"\n', encoding="utf-8")
    chosen = tmp_path / "argument"
    paths = resolve_paths(chosen, config, {"AAG_RUNTIME_DIR": str(tmp_path / "environment")})
    assert paths.source == "argument"
    assert paths.state == chosen / "state"
    assert not chosen.exists()


def test_relative_config_path_is_resolved_against_the_config_directory(tmp_path):
    config = tmp_path / "settings" / "config.toml"
    config.parent.mkdir()
    config.write_text('runtime_dir = "../local-runtime"\n', encoding="utf-8")
    paths = resolve_paths(config_file=config, environment={})
    assert paths.state == tmp_path / "local-runtime" / "state"
    assert paths.source == "local_config"


@pytest.mark.parametrize("variable", ["AAG_RUNTIME_DIR", "AAG_CONFIG_FILE"])
def test_relative_environment_path_is_rejected(variable, tmp_path, monkeypatch):
    monkeypatch.setattr("platformdirs.user_config_path", lambda *a, **k: tmp_path)
    with pytest.raises(GovernanceError) as caught:
        resolve_paths(environment={variable: "relative/path"})
    assert caught.value.code == "relative_environment_path"


def test_unavailable_explicit_path_does_not_fall_back(tmp_path):
    blocked = tmp_path / "blocked"
    blocked.write_text("a file", encoding="utf-8")
    paths = resolve_paths(runtime_dir=blocked, environment={})
    with pytest.raises(GovernanceError) as caught:
        paths.ensure()
    assert caught.value.code == "runtime_path_unavailable"
    assert paths.source == "argument"


def test_probe_exercises_and_cleans_only_its_owned_files(tmp_path):
    paths = resolve_paths(runtime_dir=tmp_path / "espaço ç", environment={})
    result = paths.probe()
    assert result["status"] == "passed"
    assert all(not list(Path(item).iterdir()) for item in result["checked"])


@pytest.mark.parametrize("marker", [".git", ".aag/project.yaml", ".aag/workspace.yaml"])
def test_private_path_refuses_project_and_worktree_ancestors(tmp_path, marker):
    target = tmp_path / "nested" / "private"
    assert private_path(target) == target
    path = tmp_path / marker
    path.parent.mkdir(exist_ok=True)
    path.touch()
    with pytest.raises(GovernanceError) as caught:
        private_path(target)
    assert caught.value.code == "private_path_in_workspace"
    assert not target.parent.exists()


def test_private_paths_still_refuse_hardlinks(tmp_path):
    original = tmp_path / "config"
    original.touch()
    alias = tmp_path / "alias"
    alias.hardlink_to(original)
    for check in (direct, private_path):
        with pytest.raises(GovernanceError) as caught:
            check(alias)
        assert caught.value.code == "discovery_link_rejected"
