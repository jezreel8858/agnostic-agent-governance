"""Operator registration, destination binding and lazy discovery."""

import json
import os
import sqlite3
from pathlib import Path

import pytest

from aag.adapters.storage.paths import resolve_paths
from aag.application.project import initialize
from aag.application.service import Ecosystem
from aag.domain.errors import GovernanceError


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.delenv("AAG_RUNTIME_DIR", raising=False)
    monkeypatch.delenv("AAG_CONFIG_FILE", raising=False)
    path = tmp_path / "config.toml"
    for name in ("a", "b"):
        (tmp_path / name).mkdir()
    initialize(tmp_path / "a", "not-an-alias")
    path.write_text('runtime_dir = "state-dir"\n[ecosystems.dev.projects]\napi="a"\nweb="b"\n',
                    encoding="utf-8")
    return path


def test_discovery_reads_only_manifests_no_code_no_store(config, monkeypatch):
    base = config.parent
    (base / "a" / "secret.txt").write_bytes(b"never read")
    with config.open("a", encoding="utf-8") as out:
        out.write('offline="not-here"\n[ecosystems.private.projects]\ninternal="a"\n'
                  '[knowledge.connections.private]\nenabled=false\n')
    opened = []
    original = os.open

    def observe(path, *args, **kwargs):
        opened.append(path)
        return original(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", lambda *a, **kw: pytest.fail("opened a store"))
        patch.setattr(os, "open", observe)
        eco = Ecosystem("dev", config_file=config)
        assert not opened
        report = eco.projects()
        assert opened == [base / "a" / ".aag" / "project.yaml"]
        assert not (base / "state-dir").exists()
        assert "private" not in json.dumps(report) and "secret" not in json.dumps(report)
        api, offline, web = report["projects"]
        assert api["alias"] == "api" and api["project_id"] == "not-an-alias"
        assert api["available"] and api["initialized"]
        assert not offline["available"] and offline["reason"]["code"] == "workspace_unavailable"
        assert web["available"] and not web["initialized"]
        assert web["reason"]["code"] == "project_not_initialized"
        assert eco.resolve(api["project_ref"]) == base / "a"
    with pytest.raises(GovernanceError, match="directory unavailable"):
        eco.service(offline["project_ref"])
    assert eco.service(api["project_ref"]).workspace == base / "a"


@pytest.mark.parametrize("extra", [
    'API="c"', '"a.b"="c"', '"1invalid"="c"', '"ç"="c"', 'alias=""', 'alias=12',
    'alias="c*"', 'alias="a/../a"', 'alias="a/nested"', 'alias="A/nested"', 'alias="."',
    '[ecosystems.DEV.projects]\nthird="c"', '[ecosystems.dev.options]\noption="unknown"',
    *['alias="state-dir/' + part + '"' for part in ("state", "cache", "tmp", "logs")],
])
def test_ambiguous_or_unsafe_registrations_are_refused_before_state_creation(config, extra):
    with config.open("a", encoding="utf-8") as out:
        out.write(extra + "\n")
    with pytest.raises(GovernanceError):
        Ecosystem("dev", config_file=config)
    assert not (config.parent / "state-dir").exists()


def test_limits_and_explicit_selection(config):
    with config.open("a", encoding="utf-8") as out:
        for index in range(62):
            out.write(f'p{index}="project-{index}"\n')
    assert len(Ecosystem("dev", config_file=config).projects()["projects"]) == 64
    with pytest.raises(GovernanceError, match="registered ecosystem"):
        Ecosystem("other", config_file=config)
    with config.open("a", encoding="utf-8") as out:
        out.write('extra="65"\n')
    with pytest.raises(GovernanceError, match="64"):
        Ecosystem("dev", config_file=config)


def test_config_and_effective_runtime_must_be_external(config, monkeypatch):
    root = config.parent / "a"
    inside = root / "local.toml"
    inside.write_text('[ecosystems.dev.projects]\napi="."\n', encoding="utf-8")
    with pytest.raises(GovernanceError, match="outside registered"):
        Ecosystem("dev", config_file=inside, runtime_dir=config.parent / "external")
    monkeypatch.setenv("AAG_CONFIG_FILE", str(config))
    monkeypatch.setenv("AAG_RUNTIME_DIR", str(root / "unsafe"))
    with pytest.raises(GovernanceError, match="outside registered"):
        Ecosystem("dev")
    chosen = config.parent / "override"
    eco = Ecosystem("dev", runtime_dir=chosen)
    ref = eco.projects()["projects"][0]["project_ref"]
    assert eco.service(ref).paths == resolve_paths(chosen, config)
    assert not (root / "unsafe").exists()


def test_reference_cannot_follow_alias_or_namespace_change_even_on_a_warm_service(config, monkeypatch):
    eco = Ecosystem("dev", config_file=config)
    ref = eco.projects()["projects"][0]["project_ref"]
    assert eco.service(ref).workspace == config.parent / "a"
    other = Ecosystem("dev", config_file=config, runtime_dir=config.parent / "other")
    for invalid in (ref, "api", str(config.parent / "a"), "API@" + ref.split("@")[1], "a" * 130):
        with pytest.raises(GovernanceError) as err:
            other.service(invalid)
        assert err.value.code == "invalid_project_ref"
    with monkeypatch.context() as patch:
        patch.setenv("AAG_RUNTIME_DIR", str(config.parent / "different"))
        with pytest.raises(GovernanceError, match="restart"):
            eco.service(ref)
    config.write_text('runtime_dir = "state-dir"\n[ecosystems.dev.projects]\napi="b"\n', encoding="utf-8")
    with pytest.raises(GovernanceError, match="restart"):
        eco.service(ref)
    restarted = Ecosystem("dev", config_file=config)
    with pytest.raises(GovernanceError, match="stale"):
        restarted.service(ref)
    assert restarted.resolve(restarted.projects()["projects"][0]["project_ref"]) == config.parent / "b"


@pytest.mark.parametrize("redirect", ["workspace", "state", "namespace", "database", "lock"])
def test_redirection_after_initialization_is_rejected(config, redirect):
    eco = Ecosystem("dev", config_file=config)
    ref = eco.projects()["projects"][0]["project_ref"]
    svc = eco.service(ref)
    with svc.workspace_lock:
        pass
    path = {"workspace": svc.workspace, "state": svc.paths.state, "namespace": svc.store.database.parent,
            "database": svc.store.database, "lock": svc.workspace_lock.path}[redirect]
    moved = path.rename(path.with_name(path.name + "-moved"))
    try:
        path.symlink_to(moved, target_is_directory=moved.is_dir())
    except OSError:
        if moved.is_dir() and os.name == "nt":
            import _winapi

            _winapi.CreateJunction(str(moved), str(path))
        elif moved.is_file():
            path.hardlink_to(moved)
        else:
            pytest.skip("Cannot create links on this host")
    with pytest.raises(GovernanceError):
        eco.service(ref)
    if redirect == "workspace":
        with pytest.raises(GovernanceError, match="canonical"):
            Ecosystem("dev", config_file=config)


def test_broken_manifest_isolated_and_not_echoed(config):
    (config.parent / "a" / ".aag" / "project.yaml").write_bytes(b"private: [unfinished")
    initialize(config.parent / "b")
    entries = Ecosystem("dev", config_file=config).projects()["projects"]
    assert not entries[0]["available"] and "private" not in str(entries[0])
    assert entries[1]["initialized"]


def test_external_config_cannot_share_an_inode_with_a_project_file(config):
    (config.parent / "a" / "copy.toml").hardlink_to(config)
    with pytest.raises(GovernanceError, match="hard links"):
        Ecosystem("dev", config_file=config)


def test_directory_replacement_at_the_same_path_does_not_reuse_a_reference(config):
    eco = Ecosystem("dev", config_file=config)
    ref, web = [p["project_ref"] for p in eco.projects()["projects"]]
    root = eco.service(ref).workspace
    root.rename(root.with_name("retired"))
    root.mkdir()
    initialize(root, "not-an-alias")
    with pytest.raises(GovernanceError, match="directory changed"):
        eco.service(ref)
    assert eco.resolve(web) == config.parent / "b"
    with pytest.raises(GovernanceError, match="stale"):
        Ecosystem("dev", config_file=config).service(ref)


def test_bundle_checks_expanded_home_before_writing(config, monkeypatch):
    monkeypatch.setenv("HOME", str(config.parent))
    monkeypatch.setenv("USERPROFILE", str(config.parent))
    with pytest.raises(GovernanceError, match="outside registered"):
        Ecosystem("dev", config_file=config).render("copilot-vscode", Path("~/a/out"), "unknown")
    assert not (config.parent / "a" / "out").exists()
