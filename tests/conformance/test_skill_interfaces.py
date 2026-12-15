"""Operator-only decisions. Approvals below are synthetic, in disposable runtimes."""

import json
import socket
import subprocess
import sys

import pytest

from aag.adapters.hosts import projections
from aag.adapters.skills.seeds import SEEDS, load_seed
from aag.application.service import HOST_TARGETS, import_seeds, render_bundle, skill_library
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest
from aag.interfaces.cli import main


@pytest.fixture
def operator(tmp_path, monkeypatch, capsys):
    config = tmp_path / "operator.toml"
    config.write_text('runtime_dir = "runtime"\n[ecosystems.lab.projects]\na = "project"\n',
                      encoding="utf-8")
    (tmp_path / "project").mkdir()
    monkeypatch.delenv("AAG_RUNTIME_DIR", raising=False)
    monkeypatch.setenv("AAG_CONFIG_FILE", str(config))

    def offline(*args, **kwargs):
        pytest.fail("Unexpected network or subprocess")

    monkeypatch.setattr(socket, "getaddrinfo", offline)
    monkeypatch.setattr(socket.socket, "connect", offline)
    # Windows platform.system() itself can launch the OS version command.
    monkeypatch.setattr("platform.system", lambda: "synthetic")
    monkeypatch.setattr(subprocess, "Popen", offline)

    def cli(*args, exit_code=0):
        code = main(list(map(str, args)))
        output = capsys.readouterr()
        assert code == exit_code, output.err[:500]
        return json.loads(output.err if code == 2 else output.out)

    return cli


def test_real_offline_seeds_and_all_hosts(operator, tmp_path):
    cli = operator
    versions = cli("skills", "import", "--source", "seed", "--all")["versions"]
    assert tuple(item["skill_id"] for item in versions) == SEEDS
    selectors = []
    for item in versions:
        name, digest = item["skill_id"], item["digest"]
        seed = load_seed(name)
        assert item["status"] == "reviewed"
        assert digest == canonical_digest(seed["manifest"]) == seed["digest"]
        assert "MIT License" in seed["curated"]["LICENSE"] == seed["original"]["LICENSE"]
        assert "Copyright" in seed["curated"]["LICENSE"]
        assert set(seed["curated"]).isdisjoint({"agents/openai.yaml", "HTML-REPORT.md",
                                               "find-polluter.sh", "condition-based-waiting-example.ts"})
        view = cli("skills", "inspect", name, "--digest", digest)
        assert view["curated"] == seed["curated"]
        assert view["original"] == seed["original"]
        assert "approval" not in view["facts"]
        args = ("skills", "approve", name, "--digest", digest)
        assert cli(*args, exit_code=2)["error"]["code"] == "skill_approval_denied"
        assert cli(*args, "--reviewed", "--accept-risks")["status"] == "approved"
        selectors.extend(["--skill", name + "@" + digest])
    for target in HOST_TARGETS:
        output = tmp_path / target
        result = cli("--ecosystem", "lab", "render", "--host", target, "--output", output, *selectors)
        assert result["status"] == "rendered"
        verified = cli("skills", "verify-bundle", "--bundle", output, *selectors)
        assert len(verified["external_skills"]) == 6
        verify = ("skills", "verify-bundle", "--bundle", output, *selectors, "--host")
        assert cli(*verify, target)["status"] == "verified"
        other = "copilot-cli" if target == "copilot-vscode" else "copilot-vscode"
        assert cli(*verify, other, exit_code=2)["error"]["code"] == "skill_bundle_mismatch"
        full = ("--ecosystem", "lab", "host", "verify", "--host", target, "--bundle", output)
        assert cli(*full, *selectors)["status"] == "verified"
        assert cli(*full, *selectors[2:], exit_code=2)["error"]["code"] == "host_bundle_modified"
        root = output / {"codex": ".agents", "claude": ".claude"}.get(target, ".github") / "skills"
        for name in SEEDS:
            expected = load_seed(name)["curated"]
            actual = {p.relative_to(root / name).as_posix(): p.read_bytes()
                      for p in (root / name).rglob("*") if p.is_file()}
            assert actual == {k: v.encode() for k, v in expected.items()}
    assert not (tmp_path / "runtime/state/workspaces").exists()
    assert cli("skills", "list")["total"] == 12


def test_filesystem_curate_select_tamper_and_revoke(operator, tmp_path):
    cli = operator
    root = tmp_path / "origin"
    root.mkdir()
    (root / "SKILL.md").write_bytes(b"---\nname: demo\ndescription: A demo\n---\nSmall example.\n")
    (root / "LICENSE").write_bytes(b"Test notice")
    review = tmp_path / "review.json"
    review.write_text(json.dumps({"changes": "Namespaced.", "dependencies": "Self-contained.",
                                   "risks": "Synthetic only.", "compatibility": "Portable.",
                                   "decisions": {}}), encoding="utf-8")
    name = "sample-demo"
    q = cli("skills", "import", "--source", "filesystem", "--path", root, "--id", name)
    assert q["source_revision"] == q["source_digest"]
    digest = cli("skills", "curate", name, "--digest", q["digest"], "--license", "Example",
                 "--attribution", "Fixture", "--review", review)["digest"]
    out = tmp_path / "stage"
    render = ("--workspace", tmp_path / "project", "render", "--host", "codex",
              "--output", out, "--skill", name + "@" + digest)
    verify = ("skills", "verify-bundle", "--bundle", out, "--skill", name + "@" + digest)
    full = ("--workspace", tmp_path / "project", "host", "verify", "--host", "codex",
            "--bundle", out, "--skill", name + "@" + digest)
    assert cli(*render, exit_code=2)["error"]["code"] == "skill_not_approved"
    cli("skills", "approve", name, "--digest", digest, "--reviewed", "--accept-risks")
    assert cli(*render)["status"] == "rendered"
    assert cli(*render)["written"] == []
    assert cli(*verify)["status"] == "verified"
    assert cli(*full)["status"] == "verified"
    assert str(root) not in str(cli(*verify)["external_skills"])
    path = out / ".agents/skills/sample-demo/SKILL.md"
    saved = path.read_bytes()
    path.write_bytes(b"modified")
    assert cli(*verify, exit_code=2)["error"]["code"] == "skill_bundle_mismatch"
    assert cli(*render, exit_code=1)["status"] == "conflict"
    assert path.read_bytes() == b"modified"
    path.unlink()
    assert cli(*verify, exit_code=2)["error"]["code"] == "skill_bundle_mismatch"
    path.write_bytes(saved)
    extra = path.parent / "undeclared.md"
    extra.write_bytes(b"unexpected")
    assert cli(*verify, exit_code=2)["error"]["code"] == "skill_bundle_conflict"
    assert cli(*render, exit_code=2)["error"]["code"] == "skill_bundle_conflict"
    extra.unlink()
    sibling = path.parent.parent / "other-guide"
    sibling.mkdir()
    (sibling / "SKILL.md").write_bytes(saved)
    assert cli(*verify, exit_code=2)["error"]["code"] == "skill_bundle_conflict"
    assert cli(*render, exit_code=2)["error"]["code"] == "skill_bundle_conflict"
    cli("skills", "revoke", name, "--digest", digest, "--reason", "Test withdrawal")
    for command in (render, verify, full):
        assert cli(*command, exit_code=2)["error"]["code"] == "skill_revoked"
    assert path.read_bytes() == saved


@pytest.mark.parametrize("target", HOST_TARGETS)
@pytest.mark.parametrize("ecosystem", [False, True], ids=["workspace", "ecosystem"])
def test_canonical_render_rejects_revoked_skill_in_unfinished_stage(
    operator, tmp_path, monkeypatch, target, ecosystem,
):
    cli = operator
    name = SEEDS[0]
    version = cli("skills", "import", "--source", "seed", "--id", name)["versions"][0]
    digest = version["digest"]
    cli("skills", "approve", name, "--digest", digest, "--reviewed", "--accept-risks")
    scope = ("--ecosystem", "lab") if ecosystem else ("--workspace", tmp_path / "project")
    render = (*scope, "render", "--host", target, "--output")
    stage = tmp_path / "interrupted"
    assert cli(*render, stage, "--skill", name + "@" + digest)["status"] == "rendered"
    # Reproduce the files left behind when publication stops before the receipt.
    manifest = stage / "bundle-manifest.json"
    manifest.unlink()
    root = {"codex": ".agents", "claude": ".claude"}.get(target, ".github")
    assert (stage / root / "skills" / name / "SKILL.md").is_file()
    before = {p: p.read_bytes() for p in stage.rglob("*") if p.is_file()}
    cli("skills", "revoke", name, "--digest", digest, "--reason", "Test withdrawal")

    for module in ("storage", "seeds", "github"):
        monkeypatch.setitem(sys.modules, "aag.adapters.skills." + module, None)
    result = cli(*render, stage, exit_code=2)
    assert result["error"]["code"] == "skill_bundle_conflict"
    assert not manifest.exists()
    assert {p: p.read_bytes() for p in stage.rglob("*") if p.is_file()} == before

    clean = tmp_path / "clean"
    first = cli(*render, clean)
    again = cli(*render, clean)
    assert first["status"] == again["status"] == "rendered"
    assert not again["written"] and again["unchanged"] == first["written"]


def test_revocation_cannot_interleave_with_publication(operator, tmp_path, monkeypatch):
    other = skill_library(None)
    name = SEEDS[0]
    version = import_seeds(other, name)["versions"][0]
    digest = version["digest"]
    other.approve(name, digest, reviewed=True, accept_risks=True)
    stage = projections._stage
    observed = []

    def contended(*args):
        with pytest.raises(GovernanceError) as error:
            other.revoke(name, digest, "Synthetic race")
        observed.append(error.value.code)
        return stage(*args)

    monkeypatch.setattr(projections, "_stage", contended)
    output = tmp_path / "out"
    call = dict(workspace=tmp_path / "project", target="claude", output=output,
                host_version="unknown", runtime_dir=None, config_file=None, skills=[name + "@" + digest])
    assert render_bundle(**call)["status"] == "rendered"
    assert observed == ["workspace_busy"]
    other.revoke(name, digest, "After publication")
    assert import_seeds(other, name)["versions"][0]["status"] == "revoked"
    with pytest.raises(GovernanceError) as error:
        render_bundle(**dict(call, output=tmp_path / "other"))
    assert error.value.code == "skill_revoked"
    assert not (tmp_path / "other").exists()


def test_manifest_is_closed_and_does_not_convey_authority():
    version = load_seed(SEEDS[0])["manifest"]
    assert validate("skill_manifest", version) == version
    for field in ("approved", "dependencies", "allowed-tools", "policy", "workflow"):
        with pytest.raises(GovernanceError):
            validate("skill_manifest", {**version, field: True})
    for field in ("review", "source_revision", "license", "attribution", "curated_digest"):
        with pytest.raises(GovernanceError):
            validate("skill_manifest", {k: v for k, v in version.items() if k != field})


def test_library_boundaries_and_github_disabled(operator, tmp_path, monkeypatch):
    cli = operator
    monkeypatch.setenv("AAG_DISABLE_GITHUB_SKILLS", "1")
    result = cli("skills", "import", "--id", "test-fixture", "--source", "github",
                 "--repository", "owner/repo", "--ref", "a" * 40, "--path", "sample", exit_code=2)
    assert result["error"]["code"] == "skill_source_disabled"
    monkeypatch.setitem(sys.modules, "aag.adapters.skills.github", None)
    assert cli("skills", "import", "--source", "seed", "--id", SEEDS[0])["versions"]
    for root in (tmp_path / ".agents/skills/staging", tmp_path / "source/runtime"):
        (tmp_path / "source/.git").mkdir(parents=True, exist_ok=True)
        result = cli("--runtime-dir", root, "skills", "list", exit_code=2)
        assert result["error"]["code"] in {"runtime_inside_workspace", "unsafe_skill_storage"}
        assert not root.exists()


def test_default_cli_and_mcp_do_not_need_library(tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    from aag.interfaces.mcp import create_server

    project = tmp_path / "project"
    project.mkdir()
    runtime = tmp_path / "runtime"
    config = tmp_path / "operator.toml"
    config.write_bytes(b"")
    monkeypatch.setenv("AAG_CONFIG_FILE", str(config))
    monkeypatch.setenv("AAG_RUNTIME_DIR", str(runtime))
    # Simulate a machine without GitHub, packaged seeds, library storage or providers.
    for name in ("skills.github", "skills.seeds", "skills.storage", "knowledge.notebooklm",
                 "evidence.sync"):
        monkeypatch.setitem(sys.modules, "aag.adapters." + name, None)
    assert main(["--workspace", str(project), "init"]) == 0
    assert main(["--workspace", str(project), "render", "--host", "claude",
                 "--output", str(tmp_path / "clean")]) == 0
    server = create_server(project)
    import asyncio

    assert all("skill" not in t.name for t in asyncio.run(server.list_tools()))
    assert not (runtime / "state/skills").exists()
