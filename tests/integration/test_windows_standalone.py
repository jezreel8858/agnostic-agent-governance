"""Portable lifecycle fixtures. Native process, Inno and SDK checks run on Windows."""

import json
from pathlib import Path

import pytest

from aag.adapters import standalone as setup
from aag.adapters import standalone_files as files
from aag.adapters.installation import STATE_CONTRACT
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest


def payload(folder, version="0.2.0", contract=STATE_CONTRACT):
    folder.mkdir()
    (folder / "python").mkdir()
    (folder / "python/python.exe").write_bytes(b"synthetic interpreter")
    (folder / "aag.exe").write_bytes(version.encode())
    manifest = folder / "manifest.json"
    manifest.write_text(json.dumps({
        "schema": 1, "profile": "mcp", "architecture": "x64", "version": version,
        "files": files.inventory(folder), "state_contract": contract,
    }), encoding="ascii")
    return folder, files.digest(manifest)


def activate(home, build, mode="install", source=None):
    args = home, *build, [], mode, source
    setup.apply(*args, canonical_digest(setup.plan(*args)))


def read(home):
    return json.loads((home / "state/standalone.json").read_bytes())


@pytest.fixture
def home(tmp_path, monkeypatch):
    tmp_path = tmp_path.resolve()
    monkeypatch.setattr(setup, "_diagnose", lambda *args, **kwargs: None)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "user")
    (tmp_path / "user").mkdir()
    return tmp_path / "AAG ação"


def test_roll_forward_and_back_with_actual_different_versions(home):
    first = payload(home.parent / "first")
    second = payload(home.parent / "second", "0.2.1")
    activate(home, first)
    saved = read(home)
    activate(home, first)
    assert read(home) == saved
    config = home / "config/config.toml"
    raw = config.read_bytes() + b"\n# custom\n"
    config.write_bytes(raw)
    activate(home, second)
    promoted = read(home)
    assert promoted["previous"] == saved["active"]
    assert promoted["active"] != saved["active"]
    assert (home / "bin/aag.exe").read_bytes() == b"0.2.1"
    db = home / "runtime/state/coordination.sqlite3"
    db.parent.mkdir(parents=True)
    db.write_bytes(b"incompatible")
    with pytest.raises(GovernanceError):
        activate(home, second, "rollback")
    assert read(home) == promoted and db.read_bytes() == b"incompatible"
    db.unlink()
    activate(home, second, "rollback")
    assert read(home)["active"] == saved["active"]
    assert config.read_bytes() == raw and (home / "bin/aag.exe").read_bytes() == b"0.2.0"


@pytest.mark.parametrize("prior", [False, True])
def test_failed_validation_never_promotes_and_allows_retry(home, monkeypatch, prior):
    if prior:
        activate(home, payload(home.parent / "first"))
    before = read(home) if prior else None
    build = payload(home.parent / "second", "0.2.1")
    with monkeypatch.context() as patch:
        def fail(*args, **kwargs):
            raise OSError("candidate failed")
        patch.setattr(setup, "_diagnose", fail)
        with pytest.raises(OSError):
            activate(home, build)
    assert not (home / "state/installing.json").exists()
    assert (read(home) == before if prior else not (home / "bin/aag.exe").exists())
    activate(home, build)
    assert read(home)["active"]


def test_conflict_repair_and_preserving_unowned_files(home):
    build = payload(home.parent / "first")
    activate(home, build)
    root = home / "versions" / read(home)["active"]
    changed = root / "python/python.exe"
    changed.write_bytes(b"user")
    extra = root / "mine"
    extra.write_bytes(b"keep")
    activate(home, build)
    assert read(home)["active"] != root.name
    report = setup.remove(home, home.parent)
    assert str(changed) in report and str(extra) in report
    assert changed.read_bytes() == b"user" and extra.read_bytes() == b"keep"
    assert (home / "config/config.toml").exists()
    assert not (home / "bin/aag.exe").exists()
    activate(home, build)


def test_damaged_artifact_and_unowned_home(home):
    build = payload(home.parent / "first")
    home.mkdir()
    unknown = home / "mine"
    unknown.touch()
    with pytest.raises(GovernanceError):
        activate(home, build)
    unknown.unlink()
    (build[0] / "aag.exe").write_bytes(b"changed")
    with pytest.raises(GovernanceError):
        activate(home, build)
    assert not list(home.iterdir())


def test_migration_is_a_cold_copy_without_ownership_of_prior_hosts(home):
    config = home.parent / "old/config/config.toml"
    config.parent.mkdir(parents=True)
    original = b'runtime_dir = "../runtime"\n[mcp]\ncapabilities=["parallel"]\n'
    config.write_bytes(original)
    state = home.parent / "old/runtime/state"
    (state / "onboarding").mkdir(parents=True)
    (state / "onboarding/old.json").touch()
    (state / "inventory.json").write_bytes(b"[]")
    activate(home, payload(home.parent / "new"), source=config)
    assert config.read_bytes() == original == (home / "config/config.toml").read_bytes()
    assert not (home / "runtime/state/onboarding/old.json").exists()
    (state / "inventory.json").write_bytes(b"independent")
    assert (home / "runtime/state/inventory.json").read_bytes() == b"[]"


def test_incompatible_contract_and_changed_preview(home):
    with pytest.raises(GovernanceError):
        activate(home, payload(home.parent / "foreign", contract="future"))
    first = payload(home.parent / "first")
    activate(home, first)
    args = home, *first, [], "repair", None
    preview = setup.plan(*args)
    with (home / "config/config.toml").open("ab") as config:
        config.write(b"# changed")
    with pytest.raises(GovernanceError, match="resumo"):
        setup.apply(*args, canonical_digest(preview))
    assert len(read(home)["versions"]) == 1


def test_interrupted_after_launcher_write(home, monkeypatch):
    first = payload(home.parent / "first")
    activate(home, first)
    second = payload(home.parent / "second", "0.2.1")
    saved = read(home)
    with monkeypatch.context() as patch:
        def interrupt(path, data):
            if path.name == "standalone.json":
                raise SystemExit
            files.write(path, data)
        patch.setattr(setup, "write", interrupt)
        with pytest.raises(SystemExit):
            activate(home, second)
    assert read(home) == saved
    with pytest.raises(GovernanceError, match="interrompida"):
        activate(home, second)
    assert (home / "bin/aag.exe").read_bytes() == b"0.2.0"
    activate(home, second)
    assert read(home)["previous"] == saved["active"]
