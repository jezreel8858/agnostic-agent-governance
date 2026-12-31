"""The manifest is the only source of projected files."""

import json
import re
import shutil
import stat
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from aag import packs
from aag.adapters.hosts import project_bundle
from aag.contracts.capabilities import GROUPS
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from scripts import build_skills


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


def test_archives_are_reproducible_and_bootstrap_resolves_without_checkout(bundle, tmp_path):
    (bundle / "skills/initialize-aag/references/private.md").write_bytes(b"not declared")
    first, second = tmp_path / "build one", tmp_path / "build dois ação"
    hashes = build_skills.build(first)
    assert hashes == build_skills.build(second)
    standalone, complete = sorted(hashes)
    for name in hashes:
        assert (first / name).read_bytes() == (second / name).read_bytes()
    expected = {
        path.removeprefix("skills/"): packs.read_pack_file(path).encode()
        for skill in packs.load_manifest()["skills"]
        for path in (skill["path"], *skill.get("references", []))
    }
    with ZipFile(first / complete) as archive:
        assert archive.namelist() == sorted(expected)
        assert {path: archive.read(path) for path in archive.namelist()} == expected
    detached = tmp_path / "detached"
    with ZipFile(first / standalone) as archive:
        assert archive.namelist() == sorted(p for p in expected if p.startswith("initialize-aag/"))
        archive.extractall(detached)
    with pytest.raises(FileExistsError):
        build_skills.build(first)
    entry = detached / "initialize-aag/SKILL.md"
    assert entry.read_bytes() == expected["initialize-aag/SKILL.md"]
    bootstrap = entry.read_text(encoding="utf-8")
    assert all(term in bootstrap for term in ("Windows", "verify", "standalone", "repair", "Python", "uv"))
    installation = (entry.parent / "references/installation.md").read_text(encoding="utf-8")
    assert all(term in installation for term in (
        "AAGStandalone_is1", "distribution", "installation.manager", "standalone", "bin\\aag.exe"))
    assert installation not in bootstrap
    links = re.findall(r"\]\(([^)]+)\)", bootstrap)
    assert set(links) == {
        "references/installation.md", "references/host-configuration.md",
        "references/troubleshooting.md", "references/verification.md",
        "references/reconciliation.md", "references/selection.md",
    }
    for link in links:
        assert (entry.parent / link).read_bytes() == expected[f"initialize-aag/{link}"]
    guide = (entry.parent / "references/reconciliation.md").read_text(encoding="utf-8")
    assert 'workspace_inventory(observe="auto")' in guide
    assert all(term in guide for term in ("--dry-run", "--admit DIGEST", "--confirm DIGEST"))
    assert guide not in entry.read_text(encoding="utf-8")


def _bootstrap(resource):
    return packs.read_pack_file(f"skills/initialize-aag/{resource}")


def test_terminal_decisions_precede_bootstrap_even_without_an_installation():
    entry = _bootstrap("SKILL.md")
    before, after = entry.split("](references/installation.md)")
    decisions = dict(re.findall(r"^\| ([^|]+?) \| ([^|]+?) \|$", before, re.M))
    assert "Reuse" in decisions["Active shell compatible and allowed"]
    forbidden = decisions["PowerShell prohibited"]
    assert all(item in forbidden for item in ("Never invoke", "powershell.exe", "pwsh", "CMD", "Git Bash"))
    assert "Ask once" in decisions["Shell or permissions unknown"]
    assert "Stop before changes" in decisions["Execution blocked"]
    review = decisions["Host requires confirmation per command"]
    assert "Wait for its result" in review and "Stop on refusal" in review
    assert before.index("workspace_inventory") < before.index("missing execution tool")
    assert "A bound inventory read needs no shell" in before
    assert "A command prompt grants no application authority" in before
    assert 'generic shell such as "Program"' in before and "Do not nest shells" in before
    assert "parser error, stop" in before and "green tool card alone" in before
    assert "MINGW64 prompt alone cannot identify" in before
    assert "With project scope use project instructions" in _bootstrap("references/host-configuration.md")
    assert "Never count skill directories" in before and "verified SKILL.md" in before
    assert "](references/selection.md)" in after
    install = _bootstrap("references/installation.md")
    assert install.index("InstallLocation") < install.index("where.exe aag")
    assert "AAGStandalone_is1" in install and "standalone" in install and "uv" in install
    assert "installer_sha256" in install and "commit" in install
    assert "onboard inspect --help" in install
    assert "--home HOME onboard" not in install


def test_bootstrap_inspection_examples_preserve_the_selected_scope():
    installation = _bootstrap("references/installation.md")
    host = _bootstrap("references/host-configuration.md")
    examples = [line for line in (installation + "\n" + host).splitlines()
                if "onboard inspect --host" in line]
    assert [re.search(r"--scope (\S+)", line)[1] for line in examples] == [
        '"%SCOPE%"', '"$SCOPE"', "SCOPE",
    ]
    assert "explicit project choice" in host
    assert "same options for a repeated preview" in host
    assert "compare `changed` with the planned paths" in host
    assert "`evidence.transport`" in _bootstrap("references/verification.md")


def test_selection_and_first_query_stay_in_sync_with_the_contracts():
    selection = _bootstrap("references/selection.md")
    choices = re.findall(r"^\d+\. (.+)$", selection, re.M)
    assert choices == [
        "**Todos os 10 adicionais · 11 projetos no total**",
        "Choose individual projects",
        "Keep the anchor only",
    ]
    assert "nothing preselected" in selection and "Todos menos 3 e 8" in selection
    assert "at most one recommendation" in selection and "recomendada" in selection
    assert "--root ABS" in selection and "**without** `--source roots`" in selection
    host = _bootstrap("references/host-configuration.md")
    assert all(f"`{tool}`" in host for tool in GROUPS["parallel"])
    assert all(term in host for term in ("--mcp-surface copilot-global", "--mcp-surface vscode-local",
                                         "mcp_surface_required", "mcpServers", "servers"))
    verify = _bootstrap("references/verification.md")
    assert all(skill["id"] in verify for skill in packs.load_manifest()["skills"])
    assert "Gateway auto-start" in verify and "excludes Local" in verify
    assert "Stop acts per client" in verify and "fresh chat" in verify
    example = json.loads(re.search(r"`(\{\"request\":.+?\})`", verify)[1])
    assert "window" not in example["request"]
    request = dict(example["request"], window="bound")
    assert validate("work_request", request)["action"] == "list"


def test_manifest_extension_drives_archives_and_compact_guidance(bundle, tmp_path, monkeypatch):
    manifest = packs.load_manifest()
    entry = "skills/sample-role/SKILL.md"
    (bundle / entry).parent.mkdir()
    (bundle / entry).write_bytes(
        b"---\nname: sample-role\ndescription: Assess samples.\n---\n\nExample task."
    )
    manifest["skills"].append({"id": "sample-role", "path": entry, "responsibility": "assess samples"})
    (bundle / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    output = tmp_path / "archives"
    standalone, complete = sorted(build_skills.build(output))
    with ZipFile(output / complete) as archive:
        assert archive.read("sample-role/SKILL.md") == (bundle / entry).read_bytes()
    with ZipFile(output / standalone) as archive:
        assert "sample-role/SKILL.md" not in archive.namelist()

    original = packs.read_pack_file

    def metadata_only(path, name):
        assert path == "manifest.json"
        return original(path, name)

    monkeypatch.setattr(packs, "read_pack_file", metadata_only)
    assert "assess samples (aag-sample-role)" in packs.skill_guidance("user")
    assert "assess samples (sample-role)" in packs.skill_guidance("project")
    assert packs.projected_name("initialize-aag", "user") == "initialize-aag"
    with pytest.raises(GovernanceError):
        packs.skill_guidance("unknown")


def test_broken_bootstrap_cannot_produce_either_archive(bundle, tmp_path):
    entry = bundle / "skills/initialize-aag/SKILL.md"
    entry.write_bytes(entry.read_bytes() + b"\n[Absent](references/absent.md)\n")
    with pytest.raises(ValueError, match="references"):
        build_skills.build(tmp_path / "archives")
    assert not (tmp_path / "archives").exists()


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
