"""Operator CLI and live windows sharing one index, with independent inventory generations."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from aag.application.service import parallel_runtime
from aag.domain.errors import GovernanceError
from aag.interfaces.cli import main


@pytest.fixture
def window(tmp_path, capsys):
    a, b, web = [tmp_path / name for name in ("A", "B", "Angular")]
    for folder in (a, b, web):
        folder.mkdir()
    config = tmp_path / "operator.toml"
    config.write_text(f"runtime_dir='runtime'\n[parallel]\nallowed=['{tmp_path.as_posix()}']\n"
                      "[ecosystems.team.projects]\nA='A'\nB='B'\nAngular='Angular'\n", encoding="utf-8")

    def cli(name, *args, fails=False, ecosystem=True):
        scope = ["--ecosystem", "team"] if ecosystem else []
        code = main(["--config", str(config), *scope, "workspace",
                     *map(str, args), "--window", name])
        streams = capsys.readouterr()
        if fails:
            assert code == 2, streams
            return json.loads(streams.err)["error"]["code"]
        assert code == 0, streams
        return json.loads(streams.out)

    return cli, config, a, b, web


def test_cli_complete_partial_and_unchanged_across_two_windows(window, tmp_path, monkeypatch):
    cli, config, a, b, web = window
    monkeypatch.setenv("PATH", "")  # Static roots and non-Git flows need no Git executable.
    inventory = tmp_path / "project.code-workspace"

    def opened(*folders):
        inventory.write_text(json.dumps({"folders": [{"path": p.name} for p in folders]}), encoding="utf-8")

    opened(a, b)
    before = config.read_bytes()
    assert cli("left", "setup", "--anchor", a, "--dry-run")["status"] == "would_create"
    assert not (a / ".aag").exists() and not (tmp_path / "runtime").exists()
    assert cli("left", "setup", fails=True) == "anchor_required"
    cli("left", "setup", "--anchor", a)
    cli("right", "setup", "--anchor", a)
    args = ("sync", "--source", "code-workspace", "--inventory", inventory)
    preview = cli("left", *args, "--dry-run")
    assert not (tmp_path / "runtime/state/workspaces").exists()
    assert preview["admission_digest"] is None and len(preview["projects"]) == 2
    initial = cli("left", *args)
    cli("right", *args)
    assert initial["complete"]
    files = list((tmp_path / "runtime/state").rglob("*.sqlite3")) + [a / ".aag/project.yaml"]
    assert len(files) == 4
    stamps = {p: p.stat().st_mtime_ns for p in files}
    assert cli("left", "sync")["generation"] == initial["generation"]
    assert stamps == {p: p.stat().st_mtime_ns for p in files}
    opened(a, b, web)
    assert len(cli("left", "sync")["projects"]) == 3
    opened(a, tmp_path / "offline")
    assert not cli("left", "sync")["complete"]
    assert len(cli("left", "status")["projects"]) == 3
    opened(a, web)
    assert cli("left", "sync")["complete"]
    active = cli("left", "status")
    assert {r["alias"] for r in active["projects"]} == {"A", "Angular"}
    for row in active["projects"]:
        assert row["context"] == {"schema_version": "1", "window": "left",
                                  "inventory_generation": active["generation"],
                                  "project_ref": row["project_ref"]}
    assert {r["alias"] for r in cli("right", "status")["projects"]} == {"A", "B"}
    assert all(p.is_file() for p in files)
    assert config.read_bytes() == before


def test_cli_new_edition_preview_bound_to_window_and_stale_inventory_cannot_remove(window, tmp_path):
    cli, config, a, b, _ = window
    subprocess.run(["git", "init", "-b", "develop", str(b)], check=True, capture_output=True)
    inventory = tmp_path / "inventory.json"
    inventory.write_text(json.dumps({"schema_version": "1", "complete": True,
                                     "folders": [{"path": "A"}, {"path": "B"}]}), encoding="utf-8")
    for name in ("left", "right"):
        cli(name, "setup", "--anchor", a, ecosystem=False)
    args = ("sync", "--source", "inventory", "--inventory", inventory)
    report = cli("left", *args, "--dry-run", ecosystem=False)
    digest = report["admission_digest"]
    assert digest and not (b / ".aag").exists()
    reason = cli("right", *args, "--admit", digest, fails=True, ecosystem=False)
    assert reason == "workspace_admission_changed" and not (b / ".aag").exists()
    service = parallel_runtime("left", config_file=config).windows
    stale = service.selected()
    assert cli("left", *args, "--admit", digest, ecosystem=False)["complete"]
    assert service.sync()["complete"]  # Server selected before admission sees the committed update.
    generation = stale.pop("generation")
    with pytest.raises(GovernanceError) as err:
        service.index.publish(generation, stale)
    assert err.value.code == "inventory_conflict"
    previous = service.selected()
    entry = next(e for e in previous["projects"].values() if e["alias"] == "B")
    (b / ".git").rename(b / ".previous")
    subprocess.run(["git", "init", "-b", "develop", str(b)], check=True, capture_output=True)
    with pytest.raises(GovernanceError) as err:
        service.local(previous, entry["project_ref"])
    assert err.value.code == "checkout_changed"
    assert not service.sync()["complete"]
    assert cli("left", "status", ecosystem=False)["suspended"] == [
        {"alias": "B", "reason": "checkout_changed"}]


def test_missing_descriptor_or_substituted_database_is_never_recreated(window, tmp_path):
    cli, config, a, *_ = window
    cli("one", "setup", "--anchor", a, ecosystem=False)
    cli("one", "sync", ecosystem=False)
    service = parallel_runtime("one", config_file=config).windows
    snapshot = service.selected()
    reference = next(iter(snapshot["projects"]))
    database, = (tmp_path / "runtime/state/workspaces").rglob("runs.sqlite3")
    database.rename(database.with_suffix(".original"))
    database.touch()
    with pytest.raises(GovernanceError) as err:
        service.local(snapshot, reference)
    assert err.value.code == "database_changed" and database.stat().st_size == 0
    descriptor = a / ".aag/workspace.yaml"
    descriptor.rename(descriptor.with_suffix(".backup"))
    assert cli("one", "setup", "--anchor", a, fails=True, ecosystem=False) == "workspace_setup_required"
    assert not descriptor.exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows file URI spelling")
def test_mcp_drive_case_reuses_original_database_and_alias(window):
    cli, config, a, *_ = window
    cli("one", "setup", "--anchor", a, ecosystem=False)
    old = cli("one", "sync", ecosystem=False)
    windows = parallel_runtime("one", config_file=config).windows
    result = windows.sync(source="roots", folders=[Path(a.drive.swapcase() + str(a)[2:])])
    assert result["projects"][0]["project_ref"] == old["projects"][0]["project_ref"]
    assert result["generation"] == old["generation"]
