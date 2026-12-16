"""Real, disposable IDE inventories and checkout observations, without an IDE profile."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest

from aag.adapters import discovery
from aag.adapters.discovery import discover, read_workspace, setup
from aag.application.project import initialize, load_project
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError


def _git(folder: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, timeout=20)


def repository(folder: Path) -> Path:
    folder.mkdir(parents=True)
    _git(folder, "init", "-b", "develop")
    return folder


def inventory(file: Path, *rows, complete: bool = True) -> Path:
    payload = {"schema_version": "1", "complete": complete,
               "folders": [{"path": str(r)} if isinstance(r, Path) else r for r in rows]}
    file.write_text(json.dumps(payload), encoding="utf-8")
    return file


def sync(anchor: Path, *, admitted=None, allowed=None, **kwargs) -> dict:
    return discover(anchor, admitted=admitted or {}, allowed=allowed or [],
                    initialize=kwargs.pop("initialize", initialize), load_project=load_project,
                    **kwargs)


def test_setup_preview_closed_schema_external_and_idempotent(tmp_path):
    anchor = tmp_path / "anchor"
    anchor.mkdir()
    external = tmp_path / "external" / "workspace.yaml"
    preview = setup(anchor, dry_run=True)
    assert preview["status"] == "would_create" and "+discovery: ide" in preview["diff"]
    assert not (anchor / ".aag").exists()
    report = setup(anchor, descriptor=external)
    doc = read_workspace(anchor, descriptor=external)
    assert doc == {"schema_version": "1", "workspace_id": report["workspace_id"],
                   "anchor": ".", "discovery": "ide"}
    before = external.stat().st_mtime_ns
    assert setup(anchor, descriptor=external)["status"] == "unchanged"
    assert external.stat().st_mtime_ns == before
    assert not (anchor / ".aag").exists()
    with pytest.raises(GovernanceError):
        validate("workspace", {**doc, "allowed": ["D:/"]})
    with pytest.raises(GovernanceError):
        validate("workspace_inventory", {"schema_version": "1", "complete": True,
                                         "folders": [{"path": "A", "admit": True}]})
    original = external.read_bytes()
    for invalid in (b"runtime_dir: /tmp\n", b"anchor: .\n", b"anchor: ["):
        external.write_bytes(original + invalid)
        with pytest.raises(GovernanceError):
            setup(anchor, descriptor=external)
        assert external.read_bytes() == original + invalid


def test_vscode_jsonc_three_internal_modules_three_projects_and_no_rewrites(tmp_path):
    a, b, web = [repository(tmp_path / name) for name in ("á A", "B", "Angular")]
    for folder in ("api", "domain", "infra"):
        (a / folder).mkdir()
    setup(a)
    initialize(b, "custom-service")
    manifest = b / ".aag/project.yaml"
    custom = manifest.read_text("utf-8").replace("checks: {}", "checks:\n  keep:\n    argv: [existing]")
    manifest.write_text(custom, encoding="utf-8")
    file = tmp_path / "ide" / "saved.code-workspace"
    file.parent.mkdir()
    file.write_text(r'''{
        // Settings, strings and profiles are never interpreted as project permissions.
        "settings": {"comment":"a\"//not-comment/*x*/,]"},
        "folders":[{"path":"../á A"}, {"path":"../á A/api"}, /* note */
            {"path":"../á A/domain"}, {"path":"../á A/infra",},
            {"path":"../B"}, {"path":"../Angular",},],
    }''', encoding="utf-8")
    original = file.read_bytes()
    args = {"source": "code-workspace", "inventory": file, "allowed": [tmp_path]}
    preview = sync(a, dry_run=True, **args)
    assert len(preview["projects"]) == 3
    assert len(preview["admission_digest"]) == 64
    assert not (a / ".aag/project.yaml").exists()
    assert not (web / ".aag").exists()
    assert not list(tmp_path.rglob("*.sqlite*"))
    report = sync(a, admit=preview["admission_digest"], **args)
    assert report["complete"], report
    records = {Path(item["path"]): item for item in report["projects"]}
    assert records[a]["modules"] == ["api", "domain", "infra"]
    assert records[b]["project_id"] == "custom-service"
    assert manifest.read_text("utf-8") == custom and file.read_bytes() == original
    assert load_project(web)[0]["checks"] == {}
    assert all(not (a / m / ".aag").exists() for m in records[a]["modules"])
    aliases = {item["alias"]: path for path, item in records.items()}

    def never(*args):
        pytest.fail("idempotent sync must not initialize an existing manifest")

    again = sync(a, admitted=aliases, initialize=never, **args)
    assert again["admission_digest"] is None
    assert all(item["status"] == "ready" and not item["diff"] for item in again["projects"])


def test_policy_precedes_inspection_and_batch_rejects_substitution(tmp_path, monkeypatch):
    a, b, c = [repository(tmp_path / name) for name in ("A", "B", "C")]
    setup(a)
    file = inventory(tmp_path / "list.json", a, b)
    args = {"source": "inventory", "inventory": file}
    checked = discovery.direct

    def forbid(path, **kwargs):
        assert not path.is_relative_to(b)
        return checked(path, **kwargs)

    with monkeypatch.context() as scoped:
        scoped.setattr(discovery, "direct", forbid)
        result = sync(a, dry_run=True, **args)
    assert not result["complete"]
    assert result["projects"][0]["reason"] == "outside_discovery_policy"
    assert result["admission_digest"] is None
    digest = sync(a, allowed=[tmp_path], dry_run=True, **args)["admission_digest"]
    inventory(file, a, c)
    with pytest.raises(GovernanceError) as err:
        sync(a, allowed=[tmp_path], admit=digest, **args)
    assert err.value.code == "workspace_admission_changed"
    inventory(file, a, b)
    b.rename(tmp_path / "previous")
    repository(b)
    with pytest.raises(GovernanceError) as err:
        sync(a, allowed=[tmp_path], admit=digest, **args)
    assert err.value.code == "workspace_admission_changed"
    assert not any((p / ".aag/project.yaml").exists() for p in (a, b, c))


def test_admission_digest_binds_coverage_source_and_manifest_of_existing_project(tmp_path):
    a, c = [repository(tmp_path / name) for name in ("A", "C")]
    setup(a)
    initialize(a, "A")
    source = inventory(tmp_path / "source.json", a, c)
    args = {"allowed": [tmp_path], "source": "inventory", "inventory": source}
    digest = sync(a, dry_run=True, **args)["admission_digest"]
    assert digest
    _git(a, "symbolic-ref", "HEAD", "refs/heads/feature")
    assert digest == sync(a, dry_run=True, **args)["admission_digest"]
    alternative = inventory(tmp_path / "other.json", a, c)
    inventory(source, a, c, complete=False)
    for path in (alternative, source):
        with pytest.raises(GovernanceError) as err:
            sync(a, admit=digest, **{**args, "inventory": path})
        assert err.value.code == "workspace_admission_changed"
    inventory(source, a, c)
    manifest = a / ".aag/project.yaml"
    content = manifest.read_text("utf-8")
    manifest.write_text(content.replace("checks: {}", "checks:\n  validate:\n    argv: [test]"), "utf-8")
    with pytest.raises(GovernanceError) as err:
        sync(a, admit=digest, **args)
    assert err.value.code == "workspace_admission_changed"
    assert not (c / ".aag").exists()


@pytest.mark.parametrize("malformed", [b"[unclosed", b"[" * 2048 + b"]" * 2048])
def test_registry_preserves_invalid_files_and_reports_write_failure(tmp_path, malformed):
    a, b, c = [tmp_path / name for name in ("A", "B", "C")]
    for folder in (a, b, c):
        folder.mkdir()
    setup(a)
    (b / ".aag").mkdir()
    manifest = b / ".aag/project.yaml"
    manifest.write_bytes(malformed)
    initialized = []

    def limited(root, alias):
        if root == c:
            raise PermissionError
        initialized.append(root)
        return initialize(root, alias)

    report = sync(a, admitted={"b": b, "c": c}, initialize=limited)
    records = {Path(item["path"]): item for item in report["projects"]}
    assert not report["complete"] and initialized == [a]
    assert records[a]["status"] == "ready"
    assert records[b]["reason"] == "invalid_project_config"
    assert records[c]["reason"] == "discovery_access_denied"
    assert manifest.read_bytes() == malformed and not (c / ".aag").exists()


def test_alias_collision_partial_sources_and_registry_remapping(tmp_path):
    a = repository(tmp_path / "one/service")
    b = repository(tmp_path / "two/service")
    setup(a)
    file = inventory(tmp_path / "input.json", a, b, complete=False)
    args = {"allowed": [tmp_path], "source": "inventory", "inventory": file}
    preview = sync(a, dry_run=True, **args)
    names = {item["alias"] for item in preview["projects"]}
    assert len(names) == 2 and "inventory_partial" in preview["issues"]
    inventory(file, {"path": str(a), "alias": "api"}, {"path": str(b), "alias": "API"})
    with pytest.raises(GovernanceError) as err:
        sync(a, **args)
    assert err.value.code == "workspace_alias_conflict"
    inventory(file, {"path": str(b), "alias": "api"})
    with pytest.raises(GovernanceError) as err:
        sync(a, admitted={"api": a}, **args)
    assert err.value.code == "workspace_alias_conflict"
    with pytest.raises(GovernanceError) as err:
        sync(a, source="roots")
    assert err.value.code == "roots_unavailable"
    assert sync(a, source="roots", folders=[a])["issues"] == ["roots_coverage_unknown"]
    inventory(file, *([a] * 129))
    with pytest.raises(GovernanceError):
        sync(a, **args)


def test_linked_checkout_uses_same_repository_and_requires_metadata_policy(tmp_path):
    a = repository(tmp_path / "repo")
    linked = tmp_path / "árvore de trabalho"
    _git(a, "-c", "user.name=fixture", "-c", "user.email=test@example.invalid",
         "commit", "--allow-empty", "-m", "base")
    _git(a, "worktree", "add", "-b", "feature", str(linked))
    setup(a)
    result = sync(a, source="roots", folders=[a, linked], dry_run=True, allowed=[linked])
    records = {Path(item["path"]): item for item in result["projects"]}
    assert records[linked]["linked"] and not records[a]["linked"]
    assert records[linked]["repository_id"] == records[a]["repository_id"]
    assert records[linked]["workspace_id"] != records[a]["workspace_id"]
    setup(linked)
    denied = sync(linked, dry_run=True)
    assert denied["projects"][0]["reason"] == "outside_discovery_policy"


def test_nested_git_and_ambiguous_roots_are_not_published(tmp_path):
    a = repository(tmp_path / "A")
    child = repository(a / "child")
    setup(a)
    for folders in ([child], [a, child]):
        with pytest.raises(GovernanceError) as err:
            sync(a, source="roots", folders=folders)
        assert err.value.code == "overlapping_projects"
    assert not (child / ".aag").exists()


def test_redirected_path_cannot_initialize_another_project(tmp_path):
    a, b = [repository(tmp_path / name) for name in ("A", "B")]
    setup(a)
    redirect = tmp_path / "link"
    try:
        os.symlink(b, redirect, target_is_directory=True)
    except OSError:
        pytest.skip("Directory symlinks unavailable")
    result = sync(a, source="roots", folders=[redirect], allowed=[redirect])
    assert result["projects"][0]["reason"] == "discovery_link_rejected"
    assert not (b / ".aag").exists()
