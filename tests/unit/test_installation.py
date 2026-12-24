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
from aag.adapters.installation_files import record_environment
from aag.adapters.storage.coordination import Coordination
from aag.adapters.storage.locking import WorkspaceLock
from aag.adapters.storage.schema import initialize_documents
from aag.adapters.storage.sqlite import RunStore
from aag.domain.errors import GovernanceError
from aag.interfaces.cli import main


def test_bootstrap_without_site_packages(tmp_path):
    source = Path(__file__).resolve().parents[2] / "src"
    home = tmp_path / "operação local"
    probe = """
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
assert not any("site-packages" in Path(p).parts for p in sys.path)
from aag.adapters.installation import manage
from aag.adapters.storage.paths import direct, private_path
from aag.contracts.managed import managed_selector, parse_selector

home = Path(sys.argv[2])
assert direct(home.parent) and private_path(home) == home
active = {"id": "123456abcdef", "mcp": False}
site = Path("Lib/site-packages")
assert parse_selector(managed_selector(active, None, site), site) == (active, None)
plan = manage(command="setup", home=home, dry_run=True, bootstrap=True)
assert plan["status"] == "planned" and plan["missing"]
assert "aag.contracts.validation" not in sys.modules
assert "aag.contracts.distribution" not in sys.modules
"""
    subprocess.run(
        [sys.executable, "-I", "-S", "-B", "-c", probe, source, home],
        cwd=tmp_path,
        check=True,
        timeout=30,
    )
    assert not home.exists()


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

    def stage(home, wheel, wheelhouse, with_mcp, work, pending, requirements):
        directory.mkdir()
        pending.callback(installation._discard, home, directory)
        return candidate

    def validate(home, selected, work, *, entry=False, replacing=False):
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


def _managed(home):
    manage(command="setup", home=home)
    with WorkspaceLock(home / "installation.lock"):
        active = {"id": "a" * 12, "version": "2", "mcp": True}
        previous = {"id": "b" * 12, "version": "1", "mcp": True}
        pointer = home / "entry" / installation._SITE / "aag.pth"
        pointer.parent.mkdir(parents=True)
        pointer.write_text(installation._selection(active, previous), encoding="ascii")
        for root in (home / "entry", home / "versions" / active["id"],
                     home / "versions" / previous["id"]):
            root.mkdir(parents=True, exist_ok=True)
            (root / "pyvenv.cfg").write_bytes(b"home = trusted")
            (root / "executable").write_bytes(b"stub")
            record_environment(root, pointer)
    return pointer


@pytest.mark.parametrize("change", [
    "PRAGMA user_version=2", "DROP TABLE links", "ALTER TABLE trees ADD COLUMN extra BLOB",
    "DROP TABLE sessions", "CREATE TRIGGER x AFTER INSERT ON works BEGIN SELECT 1; END",
    "UPDATE windows SET data='[]'",
    "INSERT INTO trees(data,lease) VALUES ('{}','{}')",
])
def test_coordination_layout_is_checked_without_changing_its_entries(tmp_path, change, monkeypatch):
    pointer = _managed(tmp_path)
    before = pointer.read_bytes()
    index = Coordination(tmp_path / "runtime" / "state", "namespace", "window")
    index.publish(0, {"scope": "A"})
    index.create(index.snapshot(), "issue-16", "new-work")
    monkeypatch.setattr(installation, "_validate", lambda *args, **kwargs: None)
    initial = index.database.read_bytes()
    assert not manage(command="upgrade", check=True, home=tmp_path, bootstrap=True)["changed"]
    assert index.database.read_bytes() == initial
    with closing(sqlite3.connect(index.database)) as conn:
        conn.execute(change)
        conn.commit()
    incompatible = index.database.read_bytes()
    with pytest.raises(GovernanceError) as exc:
        manage(command="rollback", home=tmp_path, bootstrap=True)
    assert exc.value.code == "incompatible_state"
    assert index.database.read_bytes() == incompatible
    assert pointer.read_bytes() == before


def test_optional_document_layout_and_selected_runtime_are_checked(tmp_path, monkeypatch):
    home = tmp_path / "app"
    _managed(home)
    runtime = tmp_path / "other"
    db = runtime / "state" / "workspaces" / "w" / "runs.sqlite3"
    RunStore(db, workspace=tmp_path)
    monkeypatch.setattr(installation, "_validate", lambda *args, **kwargs: None)
    options = dict(command="upgrade", home=home, runtime=runtime, check=True)
    assert not manage(**options)["changed"]
    with closing(sqlite3.connect(db)) as conn:
        initialize_documents(conn)
        conn.commit()
    assert not manage(**options)["changed"]
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("UPDATE aag_docs_meta SET version=2")
        conn.commit()
    original = db.read_bytes()
    with pytest.raises(GovernanceError) as exc:
        manage(**options)
    assert exc.value.code == "incompatible_state" and db.read_bytes() == original


def test_legacy_client_without_coordination_contract_cannot_be_activated(tmp_path, monkeypatch):
    pointer = _managed(tmp_path)
    previous = tmp_path / "versions" / ("b" * 12)
    for name in (installation._PYTHON, installation._COMMAND):
        (previous / name).parent.mkdir(parents=True, exist_ok=True)
        (previous / name).touch()
    before = pointer.read_bytes()

    def probe(*args, **kwargs):
        if args[0] == previous / installation._COMMAND:
            return json.dumps({"version": "1"})
        return json.dumps([
            ["aag.interfaces.cli:main"], "aag-1/sqlite-4", "1", sys.implementation.cache_tag,
            installation.sysconfig.get_platform(), installation.sysconfig.get_config_var("SOABI"),
            str((previous / installation._SITE / "aag" / "__init__.py").resolve()),
        ])

    monkeypatch.setattr(installation, "_run", probe)
    with pytest.raises(GovernanceError) as exc:
        manage(command="rollback", home=tmp_path, bootstrap=True)
    assert exc.value.code == "incompatible_installation"
    assert pointer.read_bytes() == before


def test_uninstall_defaults_to_inspection_and_preserves_operator_data(tmp_path, capsys):
    home = tmp_path / "operação"
    pointer = _managed(home)
    index = Coordination(home / "runtime" / "state", "namespace", "window")
    index.publish(0, {"scope": "project"})
    unrelated = home / "versions" / ("e" * 12)
    unrelated.mkdir()
    (unrelated / "mine").write_bytes(b"keep")
    preserved = [index.database, home / "config" / "config.toml", unrelated / "mine",
                 home / "installation.lock"]
    before = {item: item.read_bytes() for item in preserved}
    command = ["uninstall", "--home", str(home)]
    assert main(command) == 0
    plan = json.loads(capsys.readouterr().out)
    assert not plan["changed"] and len(plan["targets"]) == 3 and pointer.is_file()
    assert main([*command, "--apply"]) == 0
    actual = json.loads(capsys.readouterr().out)
    assert actual["changed"] and actual["targets"] == plan["targets"]
    assert all(not Path(item).exists() for item in plan["targets"])
    assert all(item.read_bytes() == expected for item, expected in before.items())
    assert all((home / name).is_dir() for name in ("bundles", "backups", "config", "runtime"))


@pytest.mark.parametrize("foreign", ["unexpected", "hardlink", "receipt", "missing"])
def test_uninstall_rejects_unverified_files_before_removing_anything(tmp_path, foreign):
    home = tmp_path / "app"
    pointer = _managed(home)
    environment = home / "versions" / ("b" * 12)
    other = tmp_path / "external"
    other.write_bytes(b"keep")
    if foreign == "unexpected":
        (environment / "unexpected").write_bytes(b"extra")
    elif foreign == "hardlink":
        os.link(other, environment / "redirect")
    elif foreign == "receipt":
        (environment / ".aag-owner").write_text(str(other), encoding="utf8")
    else:
        (environment / ".aag-owner").unlink()
    with pytest.raises(GovernanceError):
        manage(command="uninstall", home=home, dry_run=False)
    assert pointer.is_file() and (home / "versions" / ("a" * 12) / "executable").is_file()
    assert other.read_bytes() == b"keep"


def test_uninstall_failure_identifies_remaining_environments(tmp_path, monkeypatch):
    _managed(tmp_path)
    blocked = tmp_path / "versions" / ("a" * 12)
    unlink = Path.unlink

    def in_use(path, **kwargs):
        if path == blocked / "executable":
            raise PermissionError
        return unlink(path, **kwargs)

    monkeypatch.setattr(Path, "unlink", in_use)
    with pytest.raises(GovernanceError) as exc:
        manage(command="uninstall", home=tmp_path, dry_run=False)
    assert exc.value.code == "uninstall_incomplete" and str(blocked) in str(exc.value)
    assert (tmp_path / "config" / "config.toml").is_file()


def test_manager_needs_evidence_even_in_named_folder(tmp_path, monkeypatch):
    prefix = tmp_path / "entry"
    prefix.mkdir()
    monkeypatch.setattr(sys, "prefix", str(prefix))
    assert manage(command="origin", home=None)["manager"] == "unknown"
    declared = manage(command="origin", home=None, declared="pip")
    assert declared["manager"] == "pip" and "unverified" in declared["evidence"]
    with pytest.raises(GovernanceError) as exc:
        manage(command="rollback", home=None)
    assert exc.value.code == "installation_required" and not list(prefix.iterdir())


@pytest.mark.parametrize("tool", ["uv", "pipx"])
def test_distribution_recognizes_only_receipts_for_the_loaded_package(tmp_path, monkeypatch, tool):
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    monkeypatch.setattr(installation, "__file__", str(tmp_path / installation._SITE / "aag" / "adapter.py"))
    if tool == "pipx":
        receipt = tmp_path / "pipx_metadata.json"
        content = '{"main_package":{"package":"agnostic-agent-governance","apps":["aag.exe"]}}'
    else:
        receipt = tmp_path / "uv-receipt.toml"
        content = ('[tool]\nrequirements=[{name="agnostic-agent-governance"}]\n'
                   'entrypoints=[{name="aag"}]\n')
    receipt.write_text(content, encoding="utf8")
    assert manage(command="origin", home=None)["manager"] == tool
    receipt.write_text(content.replace("agnostic-agent-governance", "other"), encoding="utf8")
    assert manage(command="origin", home=None)["manager"] == "unknown"


def test_requirements_pin_must_match_wheel_and_profile(tmp_path):
    wheel = tmp_path / "agnostic_agent_governance-1-py3-none-any.whl"
    with ZipFile(wheel, "w") as archive:
        archive.writestr("agnostic_agent_governance-1.dist-info/METADATA",
                         "Name: agnostic-agent-governance\nVersion: 1\n")
    lock = tmp_path / "requirements.lock"
    lock.write_text("agnostic-agent-governance[mcp]==1 --hash=sha256:" + "0" * 64, encoding="ascii")
    with pytest.raises(GovernanceError) as exc:
        manage(command="install", home=tmp_path / "app", wheel=wheel, wheelhouse=tmp_path,
               requirements=lock, bootstrap=True)
    assert exc.value.code == "offline_source"
    assert not (tmp_path / "app" / "versions").exists()
