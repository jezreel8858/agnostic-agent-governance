import hashlib
import json
import stat
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

from aag.adapters.hosts import TARGETS, compatibility_report, project_bundle
from aag.domain.errors import GovernanceError
from aag.packs import read_pack_file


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
    elif target == "copilot-cli":
        entry = json.loads((output / ".github/mcp.json").read_text(encoding="utf-8"))["mcpServers"]["aag"]
        assert entry["type"] == "local"
        assert set(entry["tools"]) == {
            "prepare", "run_status", "execute", "reconcile",
            "task_prepare", "task_status", "task_execute", "task_reconcile",
            "consultation_prepare", "consultation_status", "consultation_execute",
            "consultation_reconcile", "consultation_verify",
        }
    else:
        entry = json.loads((output / "jetbrains-mcp.json").read_text(encoding="utf-8"))["servers"]["aag"]
    assert entry["command"] == "aag"
    assert entry["args"] == ["--workspace", str(workspace), "--runtime-dir", str(runtime),
                             "--config", str(config), "mcp"]


@pytest.mark.parametrize("target", ["copilot-cli", "copilot-jetbrains"])
def test_task_bundle_keeps_reviewer_restricted_and_operator_approval_separate(tmp_path, target):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    output = tmp_path / target
    project_bundle(workspace, target, output)
    profile = (output / ".github/agents/aag-reviewer.agent.md").read_text(encoding="utf-8")
    assert 'tools: ["read", "search"]' in profile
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
