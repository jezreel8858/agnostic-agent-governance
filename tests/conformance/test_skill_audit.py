"""Offline catalog + exact registered projections. All decisions are disposable fixture decisions."""

import json
import shutil
import socket
import sys
from pathlib import Path

import pytest

from aag.application.service import audit_skills, import_seeds, render_bundle, skill_library
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest
from aag.interfaces.cli import main

NAME = "mattpocock-tdd"


@pytest.fixture
def setup(tmp_path, monkeypatch):
    def offline(*args, **kwargs):
        pytest.fail("Network access during offline audit")

    monkeypatch.setattr(socket, "getaddrinfo", offline)
    monkeypatch.setattr(socket.socket, "connect", offline)
    root = tmp_path / "project"
    root.mkdir()
    runtime = tmp_path / "runtime"
    config = tmp_path / "settings.toml"
    config.write_text('[observability]\nenabled=true\n', encoding="utf-8")
    return root, runtime, config


@pytest.fixture
def installation(setup, tmp_path):
    workspace, runtime, config = setup
    lib = skill_library(runtime, config, workspace)
    digest = import_seeds(lib, NAME)["versions"][0]["digest"]
    lib.approve(NAME, digest, reviewed=True, accept_risks=True)
    original, installed = tmp_path / "verified", tmp_path / "local"
    options = dict(host_version="unknown", runtime_dir=runtime, config_file=config, skills=[NAME + "@" + digest])
    render_bundle(workspace, "codex", original, **options)
    shutil.copytree(original, installed)
    result = render_bundle(workspace, "codex", original, register=True, destination=installed, **options)
    return lib, digest, dict(host="codex", base=result["inventory_digest"], destination=installed)


def rules(result):
    return {f["rule"] for f in validate("skill_audit", result)["findings"]}


def test_known_revoked_copy_survives_blocked_reprojection_and_is_never_installed_again(
    tmp_path, setup, installation, capsys,
):
    workspace, runtime, config = setup
    lib, digest, audit = installation
    installed = audit["destination"]
    external = installed / ".agents/skills" / NAME
    unrelated = external.parent / "someone-else/run.py"
    unrelated.parent.mkdir()
    unrelated.write_bytes(b"unrelated, never touched")
    (installed / "bundle-manifest.json").unlink()
    lib.revoke(NAME, digest, "Private withdrawal reason")
    (installed / "AGENTS.md").write_bytes(b"private change")
    options = dict(host_version="unknown", runtime_dir=runtime, config_file=config)
    with pytest.raises(GovernanceError) as err:
        render_bundle(workspace, "codex", tmp_path / "denied", skills=[NAME + "@" + digest], **options)
    assert err.value.code == "skill_revoked"
    assert not (tmp_path / "denied").exists()
    candidate = tmp_path / "candidate"
    render_bundle(workspace, "codex", candidate, **options)
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    assert main(["--workspace", str(workspace), "--runtime-dir", str(runtime), "--config", str(config),
                 "skills", "audit", "--host", "codex", "--destination", str(installed),
                 "--base", audit["base"]]) == 0
    out = capsys.readouterr().out
    assert "Private withdrawal" not in out and str(tmp_path) not in out and "unrelated" not in out
    report = json.loads(out)
    assert {"revoked_copy", "revoked_version"} <= rules(report)
    affected = next(f for f in report["findings"] if f["rule"] == "revoked_copy")
    assert affected["skill_id"] == NAME and affected["digest"] == digest
    assert affected["severity"] == "high" and "manually" in affected["action"]
    diff = render_bundle(workspace, "codex", candidate, destination=installed, base=audit["base"], **options)
    labels = {row["path"]: row["classification"] for row in diff["files"]}
    assert labels["AGENTS.md"] == "local_only"
    assert labels[f".agents/skills/{NAME}/SKILL.md"] == "removed"
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before
    with pytest.raises(GovernanceError):
        validate("skill_audit", {**report, "extra": "secret"})


def test_local_tampering_missing_reference_and_extra_resource_are_reported(setup, installation, tmp_path):
    _, _, audit = installation
    root = audit["destination"] / ".agents/skills" / NAME
    entry = root / "SKILL.md"
    entry.write_bytes(b"---\nname: other-identity\ndescription: Local\n---\nPrivate phrase\n")
    (root / "references/doubles.md").unlink()
    marker = tmp_path / "never"
    (root / "unapproved.py").write_text(f"open({str(marker)!r},'w').close()", encoding="utf-8")
    result = audit_skills(*setup, **audit)
    assert {"modified_file", "missing_reference", "unpermitted_resource", "scanner_blocked"} <= rules(result)
    assert "Private phrase" not in json.dumps(result) and not marker.exists()
    assert entry.read_bytes().endswith(b"Private phrase\n")


def test_no_catalog_and_unavailable_library_never_open_storage(setup, installation, monkeypatch):
    _, _, audit = installation
    monkeypatch.setitem(sys.modules, "aag.adapters.skills.storage", None)
    disabled = audit_skills(*setup, **audit, no_catalog=True)
    assert disabled["catalog"] == "disabled" and "catalog_unverified" in rules(disabled)
    assert disabled["checked_versions"] == 0 and disabled["checked_skills"] >= 5
    absent = audit_skills(*setup, **audit)
    assert absent["catalog"] == "unavailable" and "catalog_unverified" in rules(absent)


def test_empty_catalog_and_incomplete_host_scope_never_create_runtime(setup):
    assert audit_skills(*setup)["catalog"] == "missing"
    assert audit_skills(*setup, no_catalog=True)["status"] == "not_verified"
    with pytest.raises(GovernanceError, match="--base"):
        audit_skills(*setup, host="copilot-cli")
    assert not setup[1].exists()


def test_invalid_catalog_binding_or_orphan_is_detected_without_disclosing_local_facts(setup, installation):
    _, digest, audit = installation
    catalog = setup[1] / "state/skills/catalog.json"
    index = json.loads(catalog.read_bytes())
    index[digest]["approval"]["digest"] = "0" * 64
    catalog.write_bytes(json.dumps(index).encode())
    assert {"invalid_approval", "unapproved_copy"} <= rules(audit_skills(*setup, **audit))
    index[digest]["owner"] = "a" * 64
    catalog.write_bytes(json.dumps(index).encode())
    assert "identity_conflict" in rules(audit_skills(*setup, **audit))
    del index[digest]
    catalog.write_bytes(json.dumps(index).encode())
    assert "orphaned_copy" in rules(audit_skills(*setup, **audit))


def test_content_addressed_catalog_corruption_and_retired_policy(setup, installation):
    _, digest, _ = installation
    catalog = setup[1] / "state/skills/catalog.json"
    index = json.loads(catalog.read_bytes())
    path = catalog.parent / "objects" / (digest + ".json")
    doc = json.loads(path.read_bytes())
    path.write_bytes(b"{}")
    assert "catalog_integrity" in rules(audit_skills(*setup))
    doc["admission_policy_version"] = "retired"
    old = canonical_digest(doc)
    (path.parent / (old + ".json")).write_bytes(json.dumps(doc).encode())
    index[old] = index.pop(digest)
    catalog.write_bytes(json.dumps(index).encode())
    assert "incompatible_policy" in rules(audit_skills(*setup))


def test_redirects_are_reported_without_reading_target_bytes(setup, installation, monkeypatch):
    _, _, audit = installation
    blocked = audit["destination"] / ".agents/skills" / NAME / "references"
    original = Path.is_junction
    monkeypatch.setattr(Path, "is_junction", lambda p: p == blocked or original(p))
    assert "unsafe_path" in rules(audit_skills(*setup, **audit))
