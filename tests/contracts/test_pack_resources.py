"""The manifest is the only source of projected files."""

import json
import shutil
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from aag import packs
from aag.adapters.hosts import project_bundle
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    (tmp_path / "workspace").mkdir()
    root = tmp_path / "packs"
    source = packs.files("aag.packs").joinpath("software-engineering")
    package = shutil.copytree(source, root / "software-engineering")
    monkeypatch.setattr(packs, "files", lambda _: root)
    return package


def test_legacy_manifest_needs_no_references_and_workflows_cannot_declare_them():
    manifest = packs.load_manifest()
    manifest["skills"] = [skill for skill in manifest["skills"]
                          if skill["id"] in {"code-review", "bounded-change"}]
    assert validate("pack_manifest", manifest) == manifest
    manifest["workflows"][0]["references"] = []
    with pytest.raises(GovernanceError):
        validate("pack_manifest", manifest)


def test_planning_reference_supplies_a_portable_plan_without_requiring_a_server():
    planner = next(s for s in packs.load_manifest()["skills"] if s["id"] == "planning")
    reference = packs.read_pack_file(planner["references"][0])
    example = json.loads(reference.split("```json\n", 1)[1].split("```", 1)[0])
    assert validate("plan", example) == example


@pytest.mark.parametrize("change", [
    {"id": "code-review"},
    {"path": "skills/implementation/SKILL.md"},
    {"references": ["../outside.md"]},
    {"references": ["/tmp/unsafe.md"]},
    {"references": ["C:/outside.md"]},
    {"references": ["skills/planning/references/../private.md"]},
    {"references": ["skills/code-review/references/other.md"]},
    {"references": ["skills/planning/references/con.md"]},
    {"references": ["skills/planning/references/repeated.md"] * 2},
    {"references": [f"skills/planning/references/r{i}.md" for i in range(17)]},
])
def test_reject_unconfined_or_ambiguous_skill_declarations(bundle, change):
    manifest = packs.load_manifest()
    planner = next(s for s in manifest["skills"] if s["id"] == "planning")
    planner.update(change)
    (bundle / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(GovernanceError):
        packs.load_manifest()


@pytest.mark.parametrize("file,data", [
    ("SKILL.md", b"---\nname: code-review\ndescription: Not planning\n---\nText"),
    ("SKILL.md", b"---\nname: planning\nname: other\ndescription: Mixed\n---\nText"),
    ("references/plan-contract.md", b" "),
    ("references/plan-contract.md", b"\xff"),
    pytest.param("references/plan-contract.md", b"a" * 65537, id="oversized-reference"),
])
def test_reject_unusable_skill_before_staging(bundle, tmp_path, file, data):
    (bundle / "skills/planning" / file).write_bytes(data)
    # Loading policy must not depend on eagerly reading optional instructions.
    assert packs.load_policy()
    with pytest.raises(GovernanceError):
        project_bundle(tmp_path / "workspace", "copilot-vscode", tmp_path / "output")
    assert not (tmp_path / "output").exists()


def test_undeclared_references_stay_out_of_the_bundle(bundle, tmp_path):
    (bundle / "skills/planning/references/private.md").write_bytes(b"unused")
    output = tmp_path / "staging"
    project_bundle(tmp_path / "workspace", "copilot-vscode", output)
    assert not list(output.rglob("private.md"))


def test_missing_declared_reference_prevents_a_partial_bundle(bundle, tmp_path):
    manifest = packs.load_manifest()
    planner = next(s for s in manifest["skills"] if s["id"] == "planning")
    planner["references"].append("skills/planning/references/missing.md")
    (bundle / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(GovernanceError):
        project_bundle(tmp_path / "workspace", "copilot-vscode", tmp_path / "output")
    assert not (tmp_path / "output").exists()


def test_reject_redirected_source_before_reading_reference(bundle, tmp_path, monkeypatch):
    directory = bundle / "skills/planning/references"
    original = Path.lstat

    def simulated_redirect(path):
        if path == directory:
            return SimpleNamespace(st_mode=stat.S_IFDIR,
                                   st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
        return original(path)

    monkeypatch.setattr(Path, "lstat", simulated_redirect)
    with pytest.raises(GovernanceError, match="Redirected"):
        project_bundle(tmp_path / "workspace", "copilot-vscode", tmp_path / "output")
    assert not (tmp_path / "output").exists()
