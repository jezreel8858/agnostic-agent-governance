"""Synthetic host files. No real IDE, extension, user account or discovery is assumed."""

import json
import sys
import tomllib
from pathlib import Path

import pytest

from aag import packs
from aag.adapters.hosts import TARGETS, managed_instructions, onboarding
from aag.adapters.hosts.inventory import skills_root
from aag.contracts.capabilities import GROUPS
from aag.domain.errors import GovernanceError


def _read(path):
    return path.read_bytes() if path.is_file() else None


def _prepare(tmp_path, host="copilot-jetbrains", scope="user", **kwargs):
    workspace = tmp_path / "orçamento"
    settings = dict(
        host=host, scope=scope, workspace=workspace, home=tmp_path / "user",
        skills_dir=None, instructions_file=None, mcp_file=None,
        command=str(tmp_path / "program files" / "aag.exe"),
        args=["--workspace", str(workspace), "mcp", "--window", "one", "--skill-scope", scope],
        tools=list(GROUPS["parallel"]), read=_read,
    )
    if host == "copilot-jetbrains":
        settings.update(mcp_file=tmp_path / "ide" / "mcp.json")
        if scope == "user":
            settings.update(instructions_file=tmp_path / "ide" / "global-copilot-instructions.md")
    return onboarding.project_host(**{**settings, **kwargs})


def _put(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


def _materialize(result):
    assert not result.conflicts
    for path, content, _ in result.targets:
        _put(path, content)


def _single(result, kind):
    [(path, data)] = [(p, b) for p, b, k in result.targets if k == kind]
    return path, data


@pytest.mark.parametrize("host", TARGETS)
@pytest.mark.parametrize("scope", ["user", "project"])
def test_projects_all_canonical_skills_with_the_actual_host_surface(tmp_path, host, scope):
    result = _prepare(tmp_path, host, scope)
    assert not list(tmp_path.iterdir())
    assert not result.assisted
    _materialize(result)
    instructions_path, instructions = _single(result, "instructions")
    mcp_path, mcp = _single(result, "mcp")
    workspace = tmp_path / "orçamento"
    assert not mcp_path.is_relative_to(workspace)
    assert instructions_path.is_relative_to(workspace) == (scope == "project")
    assert str(tmp_path).encode() not in instructions
    assert packs.skill_guidance(scope) in instructions.decode()
    assert instructions.count(b'workspace_inventory(observe="auto")') == 1
    assert b'observe="force"' in instructions and b"inventory_conflict" in instructions
    assert b"refresh=true" not in instructions
    personal = {"codex": ".agents", "claude": ".claude"}.get(host, ".copilot")
    destination = (tmp_path / "user" / personal / "skills" if scope == "user"
                   else workspace / skills_root(host))
    guide = (destination / "initialize-aag/references/reconciliation.md").read_bytes()
    assert guide not in instructions and b"observation.target.status" in guide
    for item in packs.load_manifest()["skills"]:
        name = packs.projected_name(item["id"], scope)
        root = destination / name
        skill = (root / "SKILL.md").read_text(encoding="utf-8")
        assert skill.splitlines()[1] == f"name: {name}"
        if name != item["id"]:
            assert "AAG-governed" in skill.splitlines()[2]
        else:
            assert skill == packs.read_pack_file(item["path"])
        for ref in item.get("references", []):
            resource = root / ref.split("/", 2)[-1]
            assert resource.read_bytes() == packs.read_pack_file(ref).encode()
    if host == "codex":
        server = tomllib.loads(mcp.decode())["mcp_servers"]["aag"]
    else:
        server = json.loads(mcp)["servers" if host == "copilot-jetbrains" else "mcpServers"]["aag"]
    assert Path(server["command"]).is_absolute()
    assert server["args"] == ["--workspace", str(workspace), "mcp", "--window", "one",
                              "--skill-scope", scope]
    if host in {"copilot-cli", "copilot-vscode"}:
        assert server["tools"] == list(GROUPS["parallel"])
    again = _prepare(tmp_path, host, scope)
    assert not again.conflicts
    assert result.targets == again.targets
    assert "mcp_restart_required" not in again.diagnostics


def test_future_skill_metadata_and_references_follow_the_pack(tmp_path, monkeypatch):
    manifest = packs.load_manifest()
    source = "skills/migration/SKILL.md"
    reference = "skills/migration/references/steps.md"
    manifest["skills"].append({"id": "migration", "path": source, "references": [reference]})
    monkeypatch.setattr(packs, "load_manifest", lambda: manifest)
    monkeypatch.setattr(onboarding, "load_manifest", packs.load_manifest)
    extra = {source: "---\nname: migration\ndescription: Migrate projects.\n---\n[Steps](references/steps.md)",
             reference: "Steps\n"}
    monkeypatch.setattr(onboarding, "read_pack_file",
                        lambda f: extra[f] if f in extra else packs.read_pack_file(f))
    result = _prepare(tmp_path)
    _materialize(result)
    path = tmp_path / "user/.copilot/skills/aag-migration"
    assert (path / "references/steps.md").read_text() == "Steps\n"
    assert b"aag-migration" in _single(result, "instructions")[1]
    assert (path / "SKILL.md").read_bytes().splitlines()[1] == b"name: aag-migration"


def test_skill_collisions_and_precise_upgrade(tmp_path):
    directory = tmp_path / "user/.copilot/skills"
    unrelated = directory / "planning/SKILL.md"
    installed = directory / "aag-planning/SKILL.md"
    _put(unrelated, b"third-party skill")
    _put(installed, b"prior version")
    collision = _prepare(tmp_path)
    assert "skill_collision" in collision.conflicts
    assert installed not in {p for p, _, _ in collision.targets}
    upgraded = _prepare(tmp_path, owned=lambda p: p == installed)
    _materialize(upgraded)
    assert installed.read_bytes() != b"prior version"
    assert unrelated.read_bytes() == b"third-party skill"
    _put(installed.parent / "scripts/unlisted", b"not part of this skill")
    assert "skill_directory_conflict" in _prepare(tmp_path).conflicts


def test_external_selection_only_for_project_and_outside_personal_namespace(tmp_path):
    selected = {"team-tests": ({"skill_id": "team-tests"}, {"SKILL.md": "checked copy"})}
    assert "external_skill_scope" in _prepare(tmp_path, external=selected).conflicts
    result = _prepare(tmp_path, scope="project", external=selected)
    _materialize(result)
    assert (tmp_path / "orçamento/.github/skills/team-tests/SKILL.md").read_bytes() == b"checked copy"
    selected["aag-planning"] = ({"skill_id": "aag-planning"}, {"SKILL.md": "colliding copy"})
    assert "skill_id_collision" in _prepare(tmp_path, scope="project", external=selected).conflicts


def test_managed_section_keeps_bom_crlf_and_manual_text_on_both_sides(tmp_path, monkeypatch):
    path = tmp_path / "ide/global-copilot-instructions.md"
    initial = b"\xef\xbb\xbf# Existing\r\n<!-- stock -->"
    _put(path, initial)
    first = _prepare(tmp_path)
    _materialize(first)
    tail = b"## Corporate\r\nFollow our guide.\r\n"
    _put(path, path.read_bytes() + tail)
    assert _single(_prepare(tmp_path), "instructions")[1] == path.read_bytes()
    monkeypatch.setattr(managed_instructions, "skill_guidance", lambda _: "Updated guide")
    assert "instructions_modified" in _prepare(tmp_path).conflicts
    changed = _prepare(tmp_path, owned=lambda p: p == path)
    expected = (initial + b"\r\n<!-- AAG:BEGIN -->\r\n## Agnostic Agent Governance\r\n\r\n"
                b"Updated guide\r\n<!-- AAG:END -->\r\n" + tail)
    assert _single(changed, "instructions")[1] == expected


@pytest.mark.parametrize("bad", [
    b"<!-- AAG:BEGIN -->", b"<!-- AAG:END -->", b"<!-- AAG:BEGIN -->\n<!-- AAG:END beta -->",
    b"<!-- AAG:BEGIN -->\n<!-- AAG:END -->\n" * 2, b"<!-- AAG:BEGIN -->\nmanual\n<!-- AAG:END -->",
    b"\xff\xfeX\x00",
])
def test_damaged_or_changed_instructions_require_review(tmp_path, bad):
    path = tmp_path / "ide/global-copilot-instructions.md"
    _put(path, bad)
    projection = _prepare(tmp_path)
    assert any("instructions_" in item for item in projection.conflicts)
    assert path not in {p for p, _, _ in projection.targets}
    assert path.read_bytes() == bad


def test_codex_override_and_toml_append_only(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "other-user"))
    codex = tmp_path / "user/.codex"
    _put(codex / "AGENTS.override.md", b"# Override\n")
    old = b'# Keep this comment\r\n[mcp_servers.existing]\r\ncommand = "example"\r\n'
    _put(codex / "config.toml", old)
    projection = _prepare(tmp_path, "codex")
    _materialize(projection)
    assert not (tmp_path / "other-user").exists()
    assert not (codex / "AGENTS.md").exists()
    assert (codex / "AGENTS.override.md").read_bytes().startswith(b"# Override\n")
    assert (codex / "config.toml").read_bytes().startswith(old)
    reconfigured = _prepare(tmp_path, "codex", command=str(tmp_path / "new/aag"),
                            owned=lambda p: p == codex / "config.toml")
    new = _single(reconfigured, "mcp")[1]
    assert new.startswith(old)
    assert tomllib.loads(new.decode())["mcp_servers"]["aag"]["command"] == str(tmp_path / "new/aag")


def test_claude_import_is_not_repeated_or_lost(tmp_path):
    _put(tmp_path / "orçamento/AGENTS.md", b"# Project rules")
    first = _prepare(tmp_path, "claude", "project")
    _materialize(first)
    path, expected = _single(first, "instructions")
    assert path.name == "CLAUDE.md"
    assert expected.count(b"@AGENTS.md") == 1
    second = _prepare(tmp_path, "claude", "project")
    assert _single(second, "instructions") == (path, expected)


def test_json_edit_preserves_unknown_bytes_and_credential_values(tmp_path):
    before = (b'\xef\xbb\xbf{\r\n  "other": true, "servers" : {"stock": '
              b'{ "command": "tool", "env": {"KEY":"private"} }} , "unicode": "\\u1234"\r\n}')
    path = tmp_path / "ide/mcp.json"
    _put(path, before)
    first = _prepare(tmp_path)
    _materialize(first)
    merged = path.read_bytes()
    assert merged.startswith(before.split(b'} , "unicode"')[0])
    assert merged.endswith(b'} , "unicode": "\\u1234"\r\n}')
    assert json.loads(merged)["servers"]["stock"] == json.loads(before)["servers"]["stock"]
    updated = _prepare(tmp_path, command=str(tmp_path / "new/aag"), owned=lambda p: p == path)
    after = _single(updated, "mcp")[1]
    assert after.startswith(merged.split(b'"aag":')[0])
    assert json.loads(after)["servers"]["aag"]["command"] == str(tmp_path / "new/aag")
    assert "private" not in str(updated.assisted)


@pytest.mark.parametrize(("document", "code"), [
    (b'{"servers":{"aag":{"command":"aag","args":[null]}}}', "mcp_invalid_arguments"),
    (b'{"servers":{"aag":{"command":"old","args":["mcp"]}}}', "mcp_executable_changed"),
    (b'{"servers":{"another":{"command":"aag.exe","args":["mcp"]}}}', "mcp_duplicate_server"),
    (b'{"servers":{}, "servers":{}}', "mcp_duplicate_key"),
    (b'{"mcpServers":{}}', "mcp_format_mismatch"),
])
def test_unsafe_server_input_preserved(tmp_path, document, code):
    path = tmp_path / "ide/mcp.json"
    _put(path, document)
    projection = _prepare(tmp_path)
    assert code in projection.conflicts
    assert "aag" in json.loads(projection.assisted["mcp"])["servers"]
    assert not any(kind == "mcp" for _, _, kind in projection.targets)
    assert path.read_bytes() == document


def test_jsonc_and_unknown_ide_location_use_only_a_reviewable_snippet(tmp_path):
    # macOS temporary paths legitimately include a /private/ component.
    root = tmp_path / "private"
    path = root / "ide/mcp.json"
    original = b'{// operator-comment-canary\n"servers":{"other":{"env":{"KEY":"secret-canary"}}}}'
    _put(path, original)
    for result in (_prepare(root), _prepare(root, mcp_file=None)):
        assert "mcp_editor_required" in result.diagnostics
        assert not any(kind == "mcp" for _, _, kind in result.targets)
        assert json.loads(result.assisted["mcp"]) == {"servers": {"aag": {
            "command": str(root / "program files/aag.exe"),
            "args": ["--workspace", str(root / "orçamento"), "mcp", "--window", "one",
                     "--skill-scope", "user"],
        }}}
        assert path.read_bytes() == original


def test_project_and_user_conflict_and_no_private_fields_in_shared_path(tmp_path):
    _put(tmp_path / "orçamento/.mcp.json", b'{"mcpServers":{"aag":{}}}')
    assert "mcp_scope_conflict" in _prepare(tmp_path, "copilot-vscode").conflicts
    with pytest.raises(GovernanceError, match="private"):
        _prepare(tmp_path, scope="project", mcp_file=tmp_path / "orçamento/launch.json")
    with pytest.raises(GovernanceError):
        _prepare(tmp_path, skills_dir=tmp_path / "orçamento/other")
    assert "mcp_invalid_arguments" in _prepare(tmp_path, args=["mcp", None]).conflicts


def test_claude_detects_private_project_mcp_in_user_state(tmp_path):
    location = tmp_path / "user/.claude.json"
    private = {"mcpServers": {"aag": {"command": "old"}}, "hasTrustDialogAccepted": False}
    raw = json.dumps({"projects": {str(tmp_path / "orçamento"): private}}).encode()
    _put(location, raw)
    projected = _prepare(tmp_path, "claude")
    assert "mcp_scope_conflict" in projected.conflicts
    assert not any(kind == "mcp" for _, _, kind in projected.targets)
    assert location.read_bytes() == raw


def test_competing_instruction_sources_and_redundant_skill_copy(tmp_path):
    agents = tmp_path / "orçamento/AGENTS.md"
    _put(agents, b"# Existing rules")
    initial = _prepare(tmp_path)
    assert "additional_instruction_source" in initial.diagnostics and not initial.conflicts
    assert agents not in {p for p, _, _ in initial.targets}
    _put(agents, _single(initial, "instructions")[1])
    path, data, _ = next(row for row in initial.targets if row[2] == "skill")
    _put(tmp_path / "user/.agents/skills" / path.parent.name / path.name, data)
    competing = _prepare(tmp_path)
    assert "instructions_scope_conflict" in competing.conflicts
    assert "skill_duplicate" in competing.diagnostics
    assert not any(kind == "instructions" for _, _, kind in competing.targets)


def test_unrelated_managed_section_is_kept_byte_for_byte(tmp_path):
    existing = b"# Intro\n<!-- AAG:BEGIN other -->\nOther data\n<!-- AAG:END other -->\n"
    _put(tmp_path / "ide/global-copilot-instructions.md", existing)
    planned = _prepare(tmp_path)
    _materialize(planned)
    assert _single(planned, "instructions")[1].startswith(existing)
    assert _prepare(tmp_path).targets == planned.targets


def test_multiple_servers_share_identical_personal_skills_and_instructions(tmp_path):
    first = _prepare(tmp_path, profile="first")
    _materialize(first)
    second = _prepare(tmp_path, profile="second", args=["mcp", "--window", "other"])
    assert not second.conflicts
    assert [k for p, data, k in second.targets if _read(p) != data] == ["mcp"]
    assert set(json.loads(_single(second, "mcp")[1])["servers"]) == {"aag-first", "aag-second"}
    _materialize(second)
    assert "mcp_restart_required" not in _prepare(tmp_path, profile="first").diagnostics


def test_windows_or_mac_intellij_default_personal_file(tmp_path):
    projection = _prepare(tmp_path, instructions_file=None)
    if sys.platform not in {"win32", "darwin"}:
        assert "instructions_editor_required" in projection.diagnostics
        return
    base = "AppData/Local" if sys.platform == "win32" else ".config"
    assert _single(projection, "instructions")[0] == (
        tmp_path / "user" / base / "github-copilot/intellij/global-copilot-instructions.md")
