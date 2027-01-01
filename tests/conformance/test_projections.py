import hashlib
import json
import stat
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

from aag.adapters.hosts import TARGETS, compatibility_report, ecosystem_bundle, project_bundle
from aag.contracts.capabilities import tool_names
from aag.domain.errors import GovernanceError
from aag.packs import load_manifest, read_pack_file


@pytest.fixture
def workspace(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    return project


@pytest.mark.parametrize("target", TARGETS)
def test_generated_bundle_is_idempotent_and_keeps_canonical_sources(tmp_path, target):
    workspace = tmp_path / "project"
    workspace.mkdir()
    output = tmp_path / target
    first = project_bundle(workspace, target, output, host_version="fixture-version", os_name="Linux")
    before = {path.relative_to(output).as_posix(): path.read_bytes()
              for path in output.rglob("*") if path.is_file()}
    second = project_bundle(workspace, target, output, host_version="fixture-version", os_name="Linux")
    assert first["status"] == second["status"] == "rendered"
    assert second["written"] == []
    assert sorted(second["unchanged"]) == sorted(first["written"])
    assert before == {path: (output / path).read_bytes() for path in before}
    assert not list(workspace.iterdir())
    assert not any("hooks" in path for path in before)
    instruction_file = "AGENTS.md" if target in {"codex", "claude"} else ".github/copilot-instructions.md"
    instructions = read_pack_file("instructions.md")
    projected = (output / instruction_file).read_text(encoding="utf-8")
    assert instructions in projected
    assert projected.count("name each subagent") == int(target.startswith("copilot-"))
    assert "`consultation_prepare`" in instructions
    assert projected.count("`consultation_prepare`") == 1
    manifest = json.loads((output / "bundle-manifest.json").read_text(encoding="utf-8"))
    assert manifest["canonical_source_sha256"]["instructions.md"] == hashlib.sha256(instructions.encode()).hexdigest()
    for path, digest in manifest["generated_file_sha256"].items():
        assert hashlib.sha256(before[path]).hexdigest() == digest
    assert first["compatibility"]["host_version"] == "fixture-version"
    assert first["compatibility"]["live_verified"] is False
    assert first["compatibility"]["native_capabilities"]["capabilities"] == []


@pytest.mark.parametrize("target", TARGETS)
def test_mcp_configs_use_the_documented_host_format_and_bounded_tool_interface(tmp_path, target):
    workspace = tmp_path / "workspace with spaces"
    workspace.mkdir()
    output = tmp_path / target
    runtime = tmp_path / "runtime"
    config = tmp_path / "operator.toml"
    project_bundle(workspace, target, output, runtime_dir=runtime, config_file=config)
    if target == "codex":
        entry = tomllib.loads((output / ".codex/config.toml").read_text(encoding="utf-8"))["mcp_servers"]["aag"]
        profile = tomllib.loads((output / ".codex/agents/aag-reviewer.toml").read_text(encoding="utf-8"))
        assert "sandbox_mode" not in profile
        assert "approval_policy" not in profile
    elif target == "claude":
        entry = json.loads((output / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["aag"]
        assert "@AGENTS.md" in (output / "CLAUDE.md").read_text(encoding="utf-8")
    elif target in {"copilot-cli", "copilot-vscode"}:
        location = ".mcp.json" if target == "copilot-vscode" else ".github/mcp.json"
        entry = json.loads((output / location).read_text(encoding="utf-8"))["mcpServers"]["aag"]
        assert entry["type"] == ("stdio" if target == "copilot-vscode" else "local")
        assert set(entry["tools"]) == {
            "prepare", "run_status", "execute", "reconcile",
            "task_prepare", "task_status", "task_execute", "task_reconcile",
            "consultation_prepare", "consultation_status", "consultation_execute",
            "consultation_reconcile", "consultation_verify",
            "plan_register", "plan_status", "plan_record", "plan_list", "pending",
        }
    else:
        entry = json.loads((output / "jetbrains-mcp.json").read_text(encoding="utf-8"))["servers"]["aag"]
    assert entry["command"] == "aag"
    if target == "copilot-vscode":
        assert entry["args"] == ["--workspace", "${AAG_WORKSPACE}", "--runtime-dir",
                                 "${AAG_RUNTIME_DIR}", "--config", "${AAG_CONFIG_FILE}", "mcp"]
        for p in output.rglob("*"):
            if p.is_file():
                assert workspace.name not in p.read_text(encoding="utf-8")
                assert tmp_path.name not in p.read_text(encoding="utf-8")
    else:
        assert entry["args"] == ["--workspace", str(workspace), "--runtime-dir", str(runtime),
                                 "--config", str(config), "mcp"]


@pytest.mark.parametrize("tools", [["module_read"], ["pending"]])
def test_jetbrains_bundle_announces_only_configured_workflow_reads(tmp_path, workspace, tools):
    output = tmp_path / "bundle"
    project_bundle(workspace, "copilot-jetbrains", output, tools=tools)
    guidance = (output / ".github/copilot-instructions.md").read_text(encoding="utf-8")
    assert ("technical-investigation" in guidance) == ("module_read" in tools)


@pytest.mark.parametrize("target", ["copilot-cli", "copilot-jetbrains", "copilot-vscode"])
def test_task_bundle_keeps_reviewer_restricted_and_operator_approval_separate(tmp_path, target):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    output = tmp_path / target
    project_bundle(workspace, target, output)
    profile = (output / ".github/agents/aag-reviewer.agent.md").read_text(encoding="utf-8")
    expected = {"read_file", "list_dir", "file_search", "grep_search"} \
        if target == "copilot-jetbrains" else {"read", "search"}
    assert set(json.loads(profile.split("tools: ")[1].splitlines()[0])) == expected
    bundle = (output / "BUNDLE.md").read_text(encoding="utf-8")
    for name in ("task_prepare", "task_execute", "task_status", "task_reconcile"):
        assert f"`{name}`" in bundle
    assert "operator approval" in bundle
    assert "explicit revision and proposal digest" in bundle
    assert "native tools and a full shell remain outside that boundary" in bundle


def test_conflicting_user_file_is_preserved_and_prevents_partial_bundle(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    output = tmp_path / "bundle"
    output.mkdir()
    (output / "AGENTS.md").write_text("User's existing instructions\n")
    result = project_bundle(workspace, "claude", output)
    assert result["status"] == "conflict"
    assert result["conflicts"] == ["AGENTS.md"]
    assert result["written"] == []
    assert [p.name for p in output.iterdir()] == ["AGENTS.md"]
    assert (output / "AGENTS.md").read_text(encoding="utf-8") == "User's existing instructions\n"


def test_bundle_does_not_follow_symlink_into_user_configuration(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    output = tmp_path / "bundle"
    output.mkdir()
    user_config = tmp_path / "user-config"
    user_config.mkdir()
    try:
        (output / ".codex").symlink_to(user_config, target_is_directory=True)
    except OSError:
        pytest.skip("Creating symlinks requires unavailable OS permissions")
    result = project_bundle(workspace, "codex", output)
    assert result["status"] == "conflict"
    assert result["written"] == []
    assert not list(user_config.iterdir())


@pytest.mark.parametrize("kind", ["junction", "reparse"])
@pytest.mark.parametrize("location", ["output", "child"])
def test_bundle_rejects_windows_redirects_without_native_windows_claims(tmp_path, monkeypatch,
                                                                      kind, location):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    output = tmp_path / "bundle"
    output.mkdir()
    redirected = output if location == "output" else output / ".codex"
    redirected.mkdir(exist_ok=True)
    if kind == "junction":
        original = getattr(Path, "is_junction", lambda self: False)
        monkeypatch.setattr(Path, "is_junction",
                            lambda self: self == redirected or original(self), raising=False)
    else:
        original = Path.lstat

        def simulated_reparse(path):
            observed = original(path)
            if path == redirected:
                return SimpleNamespace(st_mode=observed.st_mode,
                                       st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
            return observed

        monkeypatch.setattr(Path, "lstat", simulated_reparse)
    result = project_bundle(workspace, "codex", output)
    assert result["status"] == "conflict"
    assert result["written"] == []
    assert not list(output.rglob("*.toml"))


def test_render_requires_staging_and_honest_surface_claims(tmp_path):
    with pytest.raises(GovernanceError, match="staging"):
        project_bundle(tmp_path, "claude", tmp_path)
    report = compatibility_report("copilot-jetbrains", "unknown", "Windows")
    assert report["surface"] == "jetbrains"
    assert report["native_capabilities"]["controls"] == []
    assert any(row["operation"] == "pre_tool_use" and row["support"] == "unsupported"
               for row in report["operations"])
    assert all(row["support"] == "unknown" for row in report["operations"]
               if row["mode"] == "native_enforcement")


@pytest.mark.parametrize("target", TARGETS)
def test_projected_skills_are_self_contained_and_references_stay_progressive(tmp_path, target, workspace):
    output = tmp_path / target
    project_bundle(workspace, target, output)
    manifest = json.loads((output / "bundle-manifest.json").read_text(encoding="utf-8"))
    folder = {"codex": ".agents", "claude": ".claude"}.get(target, ".github")
    entry = "AGENTS.md" if folder != ".github" else ".github/copilot-instructions.md"
    instructions = (output / entry).read_text(encoding="utf-8")
    assert 'workspace_inventory(observe="auto")' in instructions
    assert 'observe="force"' in instructions and "inventory_conflict" in instructions
    for item in load_manifest()["skills"]:
        role = item["id"]
        skill = f"{folder}/skills/{role}/SKILL.md"
        assert skill in instructions
        content = (output / skill).read_text(encoding="utf-8")
        assert content == read_pack_file(f"skills/{role}/SKILL.md")
        assert content not in instructions
    planner = output / folder / "skills/planning/SKILL.md"
    assert "](references/plan-contract.md)" in planner.read_text(encoding="utf-8")
    for reference in ("skills/planning/references/plan-contract.md",
                      "skills/initialize-aag/references/reconciliation.md"):
        data = (output / folder / reference).read_bytes()
        skill_path = (output / folder / reference).parent.parent / "SKILL.md"
        assert data.decode() not in instructions and data.decode() not in skill_path.read_text(encoding="utf-8")
        digest = hashlib.sha256(data).hexdigest()
        assert digest == manifest["generated_file_sha256"][f"{folder}/{reference}"]
        assert digest == manifest["canonical_source_sha256"][reference]


@pytest.mark.parametrize("target", TARGETS)
def test_parallel_guidance_is_progressive_and_tool_inventory_opt_in(tmp_path, target, workspace):
    ordinary = tmp_path / "ordinary"
    project_bundle(workspace, target, ordinary)
    assert "work_context" not in (ordinary / "BUNDLE.md").read_text(encoding="utf-8")
    selected = tmp_path / "parallel"
    tools = tool_names(settings={"mcp": {"capabilities": ["parallel", "collaboration"]}})
    result = project_bundle(workspace, target, selected, tools=tools)
    assert result["compatibility"]["live_verified"] is False
    guidance = (selected / "BUNDLE.md").read_text(encoding="utf-8")
    for tool in ("work_context", "workspace_inventory", "workspace_roots"):
        assert tool in guidance
    assert 'observe="auto"' in guidance and "refresh=true" not in guidance
    assert "separate window" in guidance
    folder = {"codex": ".agents", "claude": ".claude"}.get(target, ".github")
    skill = selected / folder / "skills/implementation"
    entry = (skill / "SKILL.md").read_text(encoding="utf-8")
    assert "](references/parallel-work.md)" in entry
    reference = (skill / "references/parallel-work.md").read_text(encoding="utf-8")
    assert reference == read_pack_file("skills/implementation/references/parallel-work.md")
    assert reference not in entry and reference not in guidance
    assert all(key in reference for key in ("session_ref", "worktree_ref", "claim", "expected_version"))
    for action in ("claim", "continue", "read_only", "reconcile_or_recover", "reconcile_or_release", "inspect"):
        assert f"`next={action}`" in reference
    bounded = (skill.parent / "bounded-change/SKILL.md").read_text(encoding="utf-8")
    for text in (reference, bounded):
        assert "targets[].next" in text and "next=claim" in text and "next=continue" in text
        assert "do not claim again" in " ".join(text.lower().split())
    if target in {"copilot-cli", "copilot-vscode"}:
        path = ".mcp.json" if target == "copilot-vscode" else ".github/mcp.json"
        config = json.loads((selected / path).read_text(encoding="utf-8"))
        assert config["mcpServers"]["aag"]["tools"] == tools


def test_vscode_projection_uses_the_copilot_harness_without_hook_claims(tmp_path, workspace):
    output = tmp_path / "vscode"
    report = project_bundle(workspace, "copilot-vscode", output)["compatibility"]
    assert report["surface"] == "vscode"
    assert not (output / ".vscode/mcp.json").exists()
    assert not (output / "jetbrains-mcp.json").exists()
    entry = json.loads((output / ".mcp.json").read_text())["mcpServers"]["aag"]
    assert entry["args"] == ["--workspace", "${AAG_WORKSPACE}", "mcp"]
    assert {r["mode"]: r["support"] for r in report["operations"]
            if r["operation"] == "pre_tool_use"} == {
        "event_translation": "unsupported", "native_session": "unknown",
    }


@pytest.mark.parametrize("conflict", [".mcp.json", ".github/skills/planning/references/plan-contract.md"])
def test_vscode_conflicts_prevent_partial_updates(tmp_path, conflict, workspace):
    output = tmp_path / "vscode"
    saved = output / conflict
    saved.parent.mkdir(parents=True)
    saved.write_bytes(b"operator changes")
    result = project_bundle(workspace, "copilot-vscode", output)
    assert result["status"] == "conflict"
    assert result["conflicts"] == [conflict]
    assert saved.read_bytes() == b"operator changes"
    assert not result["written"]


def test_vscode_rejects_a_redirected_skill_reference_directory(tmp_path, monkeypatch, workspace):
    output = tmp_path / "vscode"
    redirected = output / ".github/skills/planning/references"
    redirected.mkdir(parents=True)
    original = Path.is_junction
    monkeypatch.setattr(Path, "is_junction", lambda self: self == redirected or original(self))
    result = project_bundle(workspace, "copilot-vscode", output)
    assert result["conflicts"] == [".github/skills/planning/references/plan-contract.md"]
    assert not result["written"]


@pytest.mark.parametrize("target,filename,section", [
    ("copilot-jetbrains", "jetbrains-mcp.json", "servers"),
    ("copilot-vscode", "mcp-config.json", "mcpServers"),
    ("copilot-cli", "mcp-config.json", "mcpServers"),
    ("codex", ".codex/config.toml", "mcp_servers"),
    ("claude", ".mcp.json", "mcpServers"),
])
def test_ecosystem_bundle_projects_one_server_and_only_pack_content(tmp_path, target, filename, section):
    config = tmp_path / "local settings.toml"
    config.write_text('[ecosystems.seguros.projects]\na="private-project"\nb="other-project"\n')
    runtime = tmp_path / "local runtime"
    output = tmp_path / target
    options = {"runtime_dir": runtime, "config_file": config, "host_version": "fixture"}
    first = ecosystem_bundle("seguros", target, output, **options)
    again = ecosystem_bundle("seguros", target, output, **options)
    assert first["status"] == again["status"] == "rendered"
    assert not again["written"] and again["unchanged"] == first["written"]
    assert first["compatibility"]["live_verified"] is False
    launch = (output / filename).read_text(encoding="utf-8")
    content = tomllib.loads(launch) if target == "codex" else json.loads(launch)
    assert list(content[section]) == ["aag"]
    entry = content[section]["aag"]
    assert entry["command"] == "aag"
    assert entry["args"] == [
        "--config", str(config), "--ecosystem", "seguros", "--runtime-dir", str(runtime), "mcp",
    ]
    if target in {"copilot-vscode", "copilot-cli"}:
        assert entry["type"] == ("stdio" if target == "copilot-vscode" else "local")
        assert {"ecosystem_projects", "ecosystem_plan_status", "plan_status",
                "consultation_verify", "task_prepare"} <= set(entry["tools"])
        assert set(entry["tools"]) == set(tool_names(ecosystem=True))
        assert {"project_resolve", "plan_list", "pending"} <= set(entry["tools"])
        assert not any("approve" in name or ("resolve" in name and name != "project_resolve")
                       for name in entry["tools"])
    manifest = json.loads((output / "bundle-manifest.json").read_text(encoding="utf-8"))
    generated = manifest["generated_file_sha256"]
    assert [name for name in generated if "mcp" in name or name.endswith("config.toml")] == [filename]
    assert {Path(name).parent.name for name in generated if name.endswith("/SKILL.md")} == {
        item["id"] for item in load_manifest()["skills"]
    }
    assert any(name.endswith("/planning/references/plan-contract.md") for name in generated)
    for name, digest in generated.items():
        data = (output / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == digest
        assert b"private-project" not in data and b"other-project" not in data
        assert b"AAG_WORKSPACE" not in data


@pytest.mark.parametrize("target,filename", [
    ("copilot-vscode", "mcp-config.json"), ("copilot-jetbrains", "jetbrains-mcp.json"),
])
def test_ecosystem_bundle_does_not_overwrite_an_existing_server(tmp_path, target, filename):
    output = tmp_path / "bundle"
    output.mkdir()
    launch = output / filename
    launch.write_bytes(b"operator entry")
    result = ecosystem_bundle("seguros", target, output, config_file=tmp_path / "operator.toml")
    assert result["status"] == "conflict" and result["conflicts"] == [filename]
    assert not result["written"]
    assert list(output.iterdir()) == [launch] and launch.read_bytes() == b"operator entry"


@pytest.mark.parametrize("path", ["relative.toml", "${OTHER}/config.toml"])
def test_ecosystem_rejects_paths_that_the_client_could_resolve_differently(tmp_path, path):
    config = tmp_path / path if "$" in path else Path(path)
    with pytest.raises(GovernanceError, match="absolute paths"):
        ecosystem_bundle("seguros", "copilot-vscode", tmp_path / "bundle", config_file=config)
    assert not list(tmp_path.iterdir())


def test_ecosystem_rejects_redirected_staging_ancestor(tmp_path, monkeypatch):
    redirected = tmp_path / "redirected"
    redirected.mkdir()
    original = Path.is_junction
    monkeypatch.setattr(Path, "is_junction", lambda self: self == redirected or original(self))
    result = ecosystem_bundle("seguros", "copilot-jetbrains", redirected / "bundle",
                              config_file=tmp_path / "config.toml")
    assert result["status"] == "conflict" and not result["written"]
    assert not list(redirected.iterdir())


def test_ecosystem_preflight_rejects_a_skill_symlink(tmp_path):
    output = tmp_path / "bundle"
    github = output / ".github"
    github.mkdir(parents=True)
    user_files = tmp_path / "protected"
    user_files.mkdir()
    try:
        (github / "skills").symlink_to(user_files, target_is_directory=True)
    except OSError:
        pytest.skip("Creating symlinks requires unavailable OS permissions")
    result = ecosystem_bundle("seguros", "copilot-vscode", output, config_file=tmp_path / "config.toml")
    assert result["status"] == "conflict" and not result["written"]
    assert not list(user_files.iterdir()) and not (output / "mcp-config.json").exists()
