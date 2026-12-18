"""Operator CLI and live windows sharing one index, with independent inventory generations."""

from __future__ import annotations

import asyncio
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
    assert cli("left", *args, "--confirm", digest, fails=True, ecosystem=False) == "workspace_admission_changed"
    reason = cli("right", *args, "--admit", digest, fails=True, ecosystem=False)
    assert reason == "workspace_admission_changed" and not (b / ".aag").exists()
    service = parallel_runtime("left", config_file=config).windows
    stale = service.selected()
    assert cli("left", *args, "--admit", digest, ecosystem=False)["complete"]
    same = cli("left", "sync", "--dry-run", ecosystem=False)
    assert cli("left", "sync", "--confirm", same["selection_digest"], ecosystem=False)["generation"] == same["generation"]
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


def test_admission_rechecks_the_reviewed_composition_before_removing_a_project(window, tmp_path):
    from test_workspace_discovery import inventory, repository

    cli, _, a, b, _ = window
    c = repository(tmp_path / "C")
    source = inventory(tmp_path / "inventory.json", a, b)
    cli("one", "setup", "--anchor", a)
    args = ("sync", "--source", "inventory", "--inventory", source)
    assert cli("one", *args)["complete"]
    inventory(source, a, b, c)
    preview = cli("one", *args, "--dry-run")
    reviewed = preview["admission_digest"]
    assert reviewed and preview["removals"] == []
    inventory(source, a, c)
    assert cli("one", *args, "--admit", reviewed, fails=True) == "workspace_admission_changed"
    assert not (c / ".aag").exists()
    assert {p["alias"] for p in cli("one", "status")["projects"]} == {"A", "B"}
    preview = cli("one", *args, "--dry-run")
    revised = preview["admission_digest"]
    assert revised and revised != reviewed and preview["removals"] == ["B"]
    inventory(source, c, a)
    assert cli("one", *args, "--admit", revised)["complete"]
    assert {p["alias"] for p in cli("one", "status")["projects"]} == {"A", "C"}
    assert (b / ".aag/project.yaml").is_file()
    assert len(list((tmp_path / "runtime/state/workspaces").rglob("runs.sqlite3"))) == 3


def test_live_stdio_roots_candidate_requires_operator_preview_and_admission(tmp_path, capfd):
    pytest.importorskip("mcp")
    from test_parallel_scenario import server, setup
    from test_workspace_discovery import repository

    _, _, config = setup(tmp_path)
    roots = [tmp_path / "A"]

    def sync(*args):
        code = main(["--config", str(config), "--ecosystem", "demo", "workspace", "sync",
                     "--window", "idea", "--source", "roots", "--root", str(roots[0]),
                     "--root", str(roots[1]), *args])
        streams = capfd.readouterr()
        assert code == 0, streams
        return json.loads(streams.out)

    async def flow():
        async with server(config, roots) as call:
            first = await call("workspace_roots", window="idea")
            assert [p["alias"] for p in first["projects"]] == ["A"]
            c = repository(tmp_path / "C")
            roots.append(c)
            seen = await call("workspace_roots", window="idea")
            assert [p["alias"] for p in seen["projects"]] == ["A"]
            assert seen["candidates"] == [{"alias": "C", "path": str(c), "status": "needs_admission"}]
            assert "roots_coverage_unknown" in seen["issues"] and not seen["complete"]
            assert "--dry-run" in seen["operator_action"] and "--admit" in seen["operator_action"]
            assert "admission_digest" not in seen
            assert await call("workspace_roots", window="idea") == seen
            file = tmp_path / "demo.code-workspace"
            folders = ["A", "C", "missing", "../unapproved"]
            file.write_text(json.dumps({"folders": [{"path": name} for name in folders]}), encoding="utf-8")
            configured = await call("workspace_inventory", window="idea", refresh=True)
            assert configured["candidates"] == seen["candidates"]
            assert configured["pending"][0]["folder"] == "missing"
            assert configured["outside_policy"] == [
                {"folder": "unapproved", "reason": "outside_discovery_policy"}]
            assert "--source roots" not in configured["operator_action"]
            preview = sync("--dry-run")
            assert preview["admission_digest"] and preview["removals"] == []
            assert not (c / ".aag").exists()
            db = tmp_path / "runtime/state/workspaces"
            assert len(list(db.rglob("runs.sqlite3"))) == 1
            confirmed = sync("--admit", preview["admission_digest"])
            assert not confirmed["complete"]
            active = await call("workspace_roots", window="idea")
            assert active["generation"] == confirmed["generation"] and not active["candidates"]
            assert active["source"] == "code-workspace" and active["discovery_source"] == "roots"
            added = next(p for p in active["projects"] if p["alias"] == "C")
            result = await call("pending", project_ref=added["project_ref"], work_context=added["context"])
            assert not result["result"]["items"]
            roots.pop()
            assert await call("workspace_roots", window="idea") == active

    asyncio.run(flow())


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
