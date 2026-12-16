"""Three-way comparison uses a local operator receipt and a freshly verified candidate."""

import json
import shutil
from pathlib import Path

import pytest

from aag.adapters.hosts import TARGETS, projections
from aag.application.service import Ecosystem, render_bundle
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.projections import classify
from aag.interfaces.cli import main


@pytest.fixture
def operator(tmp_path, monkeypatch, capsys):
    root = tmp_path / "trabalho ç"
    root.mkdir()
    config = tmp_path / "config.toml"
    config.write_text('runtime_dir="runtime"\n[ecosystems.lab.projects]\na="trabalho ç"\n', encoding="utf-8")
    monkeypatch.delenv("AAG_RUNTIME_DIR", raising=False)
    monkeypatch.setenv("AAG_CONFIG_FILE", str(config))

    def call(*args, code=0):
        result = main(["--workspace", str(root), *map(str, args)])
        captured = capsys.readouterr()
        assert result == code, captured.err
        return json.loads(captured.err if code == 2 else captured.out)

    return call


@pytest.mark.parametrize("host", TARGETS)
def test_three_way_local_product_conflict_and_removal_are_read_only(operator, tmp_path, monkeypatch, host):
    old, new, installed = (tmp_path / name for name in ("original", "candidate", "local"))
    args = ["--host", host, "--host-version", "sample"]
    operator("render", *args, "--output", old)
    shutil.copytree(old, installed)
    receipt = operator("host", "register", *args, "--bundle", old, "--destination", installed)
    assert validate("host_registration", receipt)["status"] == "registered"
    assert operator("host", "register", *args, "--bundle", old, "--destination", installed) == receipt
    base = receipt["inventory_digest"]
    document = tmp_path / "runtime/state/host-inventories" / (base + ".json")
    inventory = validate("host_inventory", json.loads(document.read_bytes()))
    assert inventory["options"]["host_version"] == "sample"
    assert inventory["target"] == host and inventory["options"]["executable"] == "aag"
    assert "bundle-manifest.json" not in inventory["files"]
    instruction = "AGENTS.md" if host in {"codex", "claude"} else ".github/copilot-instructions.md"
    skill = next(path for path in inventory["files"] if path.endswith("/planning/SKILL.md"))
    reference = next(path for path in inventory["files"] if path.endswith("/references/plan-contract.md"))
    # Simulate a trusted next release (no executable or product files installed).
    read = projections.read_pack_file
    monkeypatch.setattr(projections, "read_pack_file",
                        lambda path: read(path) + ("\nRelease note.\n" if path == "instructions.md" else ""))
    operator("render", *args, "--output", new)
    diff = ("host", "diff", *args, "--bundle", new, "--destination", installed, "--base", base)
    local = installed / instruction
    assert {f["path"]: f["classification"] for f in operator(*diff)["files"]}[instruction] == "product_only"
    local.write_bytes(b"personalized")
    (installed / skill).write_bytes(b"private customization")
    (installed / reference).unlink()
    (installed / "third-party.txt").write_bytes(b"preserve")
    (installed / "bundle-manifest.json").write_bytes(b"not authoritative")
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    report = validate("host_comparison", operator(*diff))
    labels = {item["path"]: item["classification"] for item in report["files"]}
    assert report["mode"] == "three_way" and report["inventory_digest"] == base
    assert labels[instruction] == "conflict" and labels[skill] == "local_only"
    assert labels[reference] == "local_missing" and "third-party.txt" not in labels
    assert not any("private customization" in str(item) for item in report["files"])
    assert {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()} == before
    local.unlink()
    assert {f["path"]: f["classification"] for f in operator(*diff)["files"]}[instruction] == "local_removed_product_changed"
    local.write_bytes((new / instruction).read_bytes())
    assert {f["path"]: f["classification"] for f in operator(*diff)["files"]}[instruction] == "converged"
    two = operator(*diff[:-2])
    assert two["mode"] == "two_way" and two["origin"] == "origin_unavailable"
    assert "files" not in two
    (new / instruction).write_bytes(b"tampered")
    assert operator(*diff, code=2)["error"]["code"] == "host_bundle_modified"
    assert operator("host", "register", *args, "--bundle", new,
                    "--destination", installed, code=2)["error"]["code"] == "host_bundle_modified"
    assert list(document.parent.iterdir()) == [document]


def test_no_inference_from_missing_tampered_or_wrongly_bound_origin(operator, tmp_path):
    bundle = tmp_path / "bundle"
    installed = tmp_path / "local"
    operator("render", "--host", "codex", "--output", bundle)
    shutil.copytree(bundle, installed)
    options = ("--host", "codex", "--bundle", bundle, "--destination", installed)
    digest = operator("host", "register", *options)["inventory_digest"]
    diff = ("host", "diff", *options, "--base")
    assert operator(*diff, "a" * 64)["origin"] == "origin_unavailable"
    assert operator(*diff, "../bad", code=2)["error"]["code"] == "invalid_host_inventory"
    path = tmp_path / "runtime/state/host-inventories" / (digest + ".json")
    installed.rename(tmp_path / "old")
    shutil.copytree(bundle, installed)
    assert operator(*diff, digest)["mode"] == "two_way"
    doc = json.loads(path.read_bytes())
    doc["files"]["../third-party.txt"] = "0" * 64
    with pytest.raises(GovernanceError):
        validate("host_inventory", doc)
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert operator(*diff, digest)["mode"] == "two_way"
    assert operator("skills", "audit", "--base", digest, "--host", "codex",
                    "--destination", installed, code=2)["error"]["code"] == "host_inventory_unavailable"
    with pytest.raises(GovernanceError):
        validate("host_inventory", {**doc, "unknown": True})


def test_inventory_rejects_redirected_managed_files_and_protected_staging(operator, tmp_path, monkeypatch):
    bundle, installed = tmp_path / "base", tmp_path / "installed"
    args = ("--host", "codex", "--bundle", bundle, "--destination", installed)
    operator("render", "--host", "codex", "--output", bundle)
    shutil.copytree(bundle, installed)
    digest = operator("host", "register", *args)["inventory_digest"]
    original = Path.is_junction
    monkeypatch.setattr(Path, "is_junction", lambda p: p == installed / ".codex" or original(p))
    report = operator("host", "diff", *args, "--base", digest)
    assert all(f["classification"] == "unsafe_path" for f in report["files"] if f["path"].startswith(".codex/"))
    for path in (tmp_path / ".git/stage", tmp_path / "runtime/state/stage"):
        assert operator("render", "--host", "codex", "--output", path,
                        code=2)["error"]["code"] == "staging_output_required"
        assert not path.exists()


def test_ecosystem_registration_preserves_scope(operator, tmp_path):
    bundle, installed = tmp_path / "bundle", tmp_path / "installed"
    eco = Ecosystem("lab")
    eco.render("claude", bundle, "unknown")
    shutil.copytree(bundle, installed)
    base = eco.render("claude", bundle, "unknown", register=True, destination=installed)["inventory_digest"]
    report = eco.render("claude", bundle, "unknown", base=base, destination=installed)
    assert report["status"] == "identical" and report["mode"] == "three_way"
    other = tmp_path / "other"
    operator("render", "--host", "claude", "--output", other)
    mismatch = render_bundle(tmp_path / "trabalho ç", "claude", other, host_version="unknown", runtime_dir=None,
                             config_file=None, base=base, destination=installed)
    assert mismatch["mode"] == "two_way"


def test_documents_are_explicit_in_guidance_and_inventory(operator, tmp_path):
    config = tmp_path / "config.toml"
    default, opt_in = tmp_path / "default", tmp_path / "opt-in"
    operator("render", "--host", "copilot-cli", "--output", default)
    assert "memory_query" not in (default / "BUNDLE.md").read_text(encoding="utf-8")
    config.write_text('runtime_dir="runtime"\n[mcp]\ncapabilities=["documents"]\n', encoding="utf-8")
    operator("render", "--host", "copilot-cli", "--output", opt_in)
    tools = json.loads((opt_in / ".github/mcp.json").read_bytes())["mcpServers"]["aag"]["tools"]
    guidance = (opt_in / "BUNDLE.md").read_text(encoding="utf-8")
    assert set(tools) == {"memory_query", "specification_query"}
    assert all(tool in guidance for tool in tools) and "advisory data" in guidance


@pytest.mark.parametrize("base,local,candidate,expected", [
    (None, None, "a", "added"), (None, "custom", "a", "conflict"), ("a", "a", None, "removed"),
    ("a", "changed", None, "conflict"), ("a", None, None, "converged"), ("a", "a", "a", "unchanged"),
])
def test_additions_and_removals_require_explicit_comparison(base, local, candidate, expected):
    assert classify(base, local, candidate) == expected
