"""Behavioral checks for the operator's local installation."""

import json
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname
from zipfile import ZipFile

import pytest

from aag.adapters import installation
from aag.adapters.installation import manage
from aag.adapters.storage.locking import WorkspaceLock
from aag.domain.errors import GovernanceError
from aag.interfaces.cli import main


def test_setup_checks_without_writing_and_preserves_comments(tmp_path, capsys):
    home = tmp_path / "operação local"
    command = ["setup", "--home", str(home)]
    assert main([*command, "--dry-run"]) == 0
    planned = json.loads(capsys.readouterr().out)
    assert planned["status"] == "planned" and planned["missing"]
    assert main([*command, "--check"]) == 1
    assert json.loads(capsys.readouterr().out)["missing"] == planned["missing"]
    assert not home.exists()
    assert main(command) == 0
    result = json.loads(capsys.readouterr().out)
    config = Path(result["config"])
    assert config.exists() and not (home / ".aag").exists()
    assert not Path(result["runtime"]).exists()
    assert main([*command, "--check"]) == 0
    capsys.readouterr()
    original = b'\xef\xbb\xbf# operator\nruntime_dir = "../../custom"\n[ecosystems]\n'
    config.write_bytes(original)
    assert main(command) == 0
    again = json.loads(capsys.readouterr().out)
    assert not again["created"] and Path(again["runtime"]) == tmp_path / "custom"
    assert config.read_bytes() == original


@pytest.mark.parametrize("content", [b"\xff", b"invalid=", b'other = "value"', b"runtime_dir=42"])
def test_setup_conflicts_are_non_destructive(tmp_path, content):
    path = tmp_path / "config" / "config.toml"
    path.parent.mkdir()
    path.write_bytes(content)
    with pytest.raises(GovernanceError) as exc:
        manage(command="setup", home=tmp_path)
    assert exc.value.code == "installation_conflict"
    assert path.read_bytes() == content and not (tmp_path / "bundles").exists()


def test_upgrade_refuses_unmanaged_home_without_creating_it(tmp_path):
    home = tmp_path / "absent"
    with pytest.raises(GovernanceError) as exc:
        manage(command="upgrade", check=True, home=home)
    assert exc.value.code == "installation_required"
    assert not home.exists()


def test_installation_rejects_concurrent_writer_and_reuses_released_lock(tmp_path):
    # The invalid source would be checked only after acquiring the OS lock.
    script = (
        "from pathlib import Path;import sys\n"
        "from aag.adapters.installation import manage\n"
        "from aag.domain.errors import GovernanceError\n"
        "try: manage(command='install',home=Path(sys.argv[1]))\n"
        "except GovernanceError as exc: print(exc.code)\n"
    )
    command = [sys.executable, "-c", script, str(tmp_path)]
    with WorkspaceLock(tmp_path / "installation.lock"):
        assert subprocess.check_output(command, text=True, timeout=30).strip() == "workspace_busy"
    assert subprocess.check_output(command, text=True, timeout=30).strip() == "invalid_wheel"
    assert not (tmp_path / "entry").exists()


def test_offline_mode_refuses_direct_dependencies_before_creating_environment(tmp_path):
    wheel = tmp_path / "agnostic_agent_governance-1.0-py3-none-any.whl"
    with ZipFile(wheel, "w") as archive:
        archive.writestr(
            "agnostic_agent_governance-1.0.dist-info/METADATA",
            "Name: agnostic-agent-governance\nVersion: 1.0\n"
            "Requires-Dist: x @ https://example.invalid/untrusted.whl\n",
        )
    home = tmp_path / "app"
    with pytest.raises(GovernanceError) as exc:
        manage(command="install", home=home, wheel=wheel, wheelhouse=tmp_path)
    assert exc.value.code == "offline_source"
    assert not (home / "versions").exists()
    assert not (home / "config").exists()


def test_offline_find_links_ignores_network_redirects_and_later_changes(tmp_path):
    house = tmp_path / "house"
    house.mkdir()
    (house / "index.html").write_text('<a href="https://example.invalid/x.whl">x</a>')
    wheel = house / "x-1-py3-none-any.whl"
    with ZipFile(wheel, "w") as archive:
        archive.writestr("x-1.dist-info/METADATA", "Name: x\nVersion: 1\n")
    before = wheel.read_bytes()
    sources = installation._pip_sources(house, tmp_path)
    selected = Path(url2pathname(urlparse(sources[sources.index("--find-links") + 1]).path))
    wheel.write_bytes(b"replaced")
    assert "--no-index" in sources
    assert [path.name for path in selected.iterdir()] == [wheel.name]
    assert (selected / wheel.name).read_bytes() == before


def test_state_changed_while_building_candidate_blocks_activation(tmp_path, monkeypatch):
    home = tmp_path / "app"
    config = Path(manage(command="setup", home=home)["config"])
    database = home / "runtime" / "state" / "workspaces" / "sample" / "runs.sqlite3"
    database.parent.mkdir(parents=True)
    pointer = home / "entry" / installation._SITE / "aag.pth"
    pointer.parent.mkdir(parents=True)
    current = {"id": "a" * 12, "version": "1", "mcp": False}
    pointer.write_text(installation._selection(current, None), encoding="ascii")
    before = pointer.read_bytes()
    wheel = tmp_path / "agnostic_agent_governance-2-py3-none-any.whl"
    with ZipFile(wheel, "w") as archive:
        archive.writestr("agnostic_agent_governance-2.dist-info/METADATA",
                         "Name: agnostic-agent-governance\nVersion: 2\n")

    def stage_candidate(*args):
        with closing(sqlite3.connect(database)) as db:
            db.execute("PRAGMA user_version=5")
        return {"id": "b" * 12, "mcp": False}

    monkeypatch.setattr(installation, "_validate", lambda *args, **kwargs: None)
    monkeypatch.setattr(installation, "_candidate", stage_candidate)
    with pytest.raises(GovernanceError) as exc:
        manage(command="upgrade", home=home, config=config, runtime=home / "runtime", wheel=wheel)
    assert exc.value.code == "incompatible_state"
    assert pointer.read_bytes() == before


@pytest.mark.parametrize("restore_fails", [False, True])
def test_upgrade_failed_stable_command_restores_exact_selection_or_keeps_both_environments(
    tmp_path, monkeypatch, restore_fails,
):
    home = tmp_path / "installation"
    config = Path(manage(command="setup", home=home)["config"])
    pointer = home / "entry" / installation._SITE / "aag.pth"
    pointer.parent.mkdir(parents=True)
    active = {"id": "a" * 12, "version": "1", "mcp": True}
    previous = {"id": "b" * 12, "version": "0", "mcp": True}
    candidate = {"id": "c" * 12, "mcp": True}
    for release in (active, previous):
        (home / "versions" / release["id"]).mkdir(parents=True)
    original = installation._selection(active, previous).replace("\n", "\r\n").encode("ascii")
    pointer.write_bytes(original)
    wheel = tmp_path / "agnostic_agent_governance-2-py3-none-any.whl"
    with ZipFile(wheel, "w") as archive:
        archive.writestr("agnostic_agent_governance-2.dist-info/METADATA",
                         "Name: agnostic-agent-governance\nVersion: 2\n")
    directory = home / "versions" / candidate["id"]

    def stage(home, wheel, wheelhouse, with_mcp, work, pending):
        directory.mkdir()
        pending.callback(installation._discard, home, directory)
        return candidate

    def validate(home, selected, work, *, entry=False):
        if entry and selected == candidate:
            assert installation._current(home, pointer) == (candidate, active)
            raise GovernanceError("installation_failed", "Console cannot start after selection")

    replace = os.replace

    def deny_restoration(source, destination):
        if destination == pointer and Path(source).read_bytes() == original:
            raise PermissionError("selector in use")
        replace(source, destination)

    monkeypatch.setattr(installation, "_candidate", stage)
    monkeypatch.setattr(installation, "_validate", validate)
    if restore_fails:
        monkeypatch.setattr(os, "replace", deny_restoration)
    with pytest.raises(GovernanceError) as exc:
        manage(command="upgrade", home=home, config=config, runtime=home / "runtime", wheel=wheel)
    if restore_fails:
        assert exc.value.code == "installation_recovery_required"
        assert directory.is_dir() and installation._current(home, pointer) == (candidate, active)
    else:
        assert exc.value.code == "installation_failed"
        assert pointer.read_bytes() == original and not directory.exists()
    for release in (active, previous):
        assert (home / "versions" / release["id"]).is_dir()


def test_recovery_refuses_a_different_mcp_profile_even_when_active_cli_is_missing(tmp_path):
    config = Path(manage(command="setup", home=tmp_path)["config"])
    pointer = tmp_path / "entry" / installation._SITE / "aag.pth"
    pointer.parent.mkdir(parents=True)
    active = {"id": "a" * 12, "version": "2", "mcp": True}
    previous = {"id": "b" * 12, "version": "1", "mcp": False}
    original = installation._selection(active, previous).encode("ascii")
    pointer.write_bytes(original)
    with pytest.raises(GovernanceError) as exc:
        manage(command="rollback", home=tmp_path, config=config, runtime=tmp_path / "runtime")
    assert exc.value.code == "installation_conflict"
    assert pointer.read_bytes() == original
