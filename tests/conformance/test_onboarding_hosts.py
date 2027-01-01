"""Synthetic host files. No real IDE, extension, user account or discovery is assumed."""

import json
import sys
import tomllib
from pathlib import Path

import pytest

from aag import packs
from aag.adapters.hosts import TARGETS, managed_instructions, onboarding
from aag.adapters.hosts.agents import COPILOT_DELEGATION
from aag.adapters.hosts.inventory import skills_root
from aag.adapters.hosts.mcp_config import prepare_mcp_undo, restore_mcp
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


def test_copilot_summary_preserves_the_source_and_limits_of_each_result(tmp_path):
    result = _prepare(tmp_path, scope="project")
    _, instructions = _single(result, "instructions")
    text = instructions.decode()
    assert "who trusts which data from whom" in text and "missing tests" in text
    assert "name each subagent" in text and "further delegation" in text
    assert "examples into requirements" in text and "proof of absence" in text
    assert "risk and missing tests together" in text
    assert "valid behavior" in text and "condition for harm" in text
    assert "operator intervention" in text and "do not retry" in text
    assert "resource ID, reference and loaded" in text
    assert "run_subagent" not in text


def test_module_only_checkout_does_not_route_inventory_through_guidance(tmp_path):
    args = ["--workspace", str(tmp_path / "orçamento"), "mcp"]
    result = _prepare(tmp_path, scope="project", tools=list(GROUPS["modules"]), args=args)
    _, raw = _single(result, "instructions")
    assert not result.conflicts and len(raw) <= 4096
    assert b"workspace_inventory" not in raw and b"work_context" not in raw
    assert b"observe=" not in raw and b"plan_status" not in raw
    assert b"module_read {}" in raw and b"tool_uses" not in raw
    assert b"Call local tools separately" in raw and b"selection_id=selection" in raw
    assert b"trusted host focus" in raw and b"Stop on ambiguity" in raw
    assert b"exact operator approvals" in raw and b"Selection grants no access" in raw
    assert b"unavailable edits" in raw and b"conditional line" in raw
    assert b"external-evidence" in raw and b"symbol identity" in raw
    assert b"assume a provider or schema in questions" in raw and b"interval endpoints" in raw
    assert b"menu labels" in raw and b"technology choices" in raw
    assert b"exact threshold" in raw and b"before/at/after" in raw
    assert b"provider-specific errors unknown" in raw and b"supported inputs" in raw
    assert b"write-adr" in raw and b"write-readme" in raw and b"write-guide" in raw
    assert b"minimal sanitized evidence and stop" in raw
    assert b"Reading a role is not delegation" in raw
    assert b"Bounds, even read-only" not in raw
    # A catalogue listing or a direct answer may be the entire MCP interaction.
    # The checks must travel with the project, independent of the selected modules.
    explanation = b"Even in short answers, justify returns via defaults, guard result and branch"
    assert raw.index(explanation) < raw.index(b"Complex tasks:")
    for check in (
        b"Check code before asking", b"Pages omit resource", b"Unrouted list uses zero fields. Never add routing later",
        b"actual search filters", b"callers and wiring", b"ask the owner which governs",
        b"menu labels and descriptions literal", b"Without a trace to active code skip code analysis and hypotheses",
        b"Missing facts are not decisions", b"Only ask in prose for the wiring code", b"No selector",
        b"Limit migration to incompatible clients even in tables", b"each label against the result at equality",
        b"selection_id=selection copied verbatim", b"On refusal report and stop",
        b"Quote only the conflicting terms", b"Defer formulas and interval endpoints",
        b"type, unit or producer", b"full signature and guard even for homonyms",
        b"test claims without evidence", b"enabled IDs, never assume status labels",
        b"investigate-architecture", b"Empty searches cannot exclude alternatives",
        b"unverified links and decisions", b"Recheck callers at the target revision",
        b"reversible format preferences without asking", b"deliver the patch in chat",
        b"runnable assertion with concrete arguments and setup",
        b"fails before and passes after", b"Check both neighbors",
    ):
        assert raw.count(check) == 1
    for example in (b"cache.py", b"lookup", b"expires", b"fixture-v1", b"redis"):
        assert example not in raw


@pytest.mark.parametrize("modules", [False, True])
def test_jetbrains_workflow_routing_respects_the_enabled_surface(tmp_path, modules):
    tools = list(GROUPS["parallel"]) + (list(GROUPS["modules"]) if modules else [])
    result = _prepare(tmp_path, scope="project", tools=tools)
    _, raw = _single(result, "instructions")
    assert len(raw) <= 4096
    assert b'workspace_inventory(observe="auto")' in raw and b"work_context" in raw
    assert b"module_read {}" not in raw
    for marker in ("Call module_read alone", "selection_id=selection", "technical-investigation",
                   "demand-refinement", "technical-writing",
                   "signature", "concrete type", "without a slash", "next_offset", "write-guide",
                   "VCS", "linking incidents", "Omit parameters except for prompts", "provider",
                   "concrete type and storage unknown", "ask owner", "routing only, never observe",
                   "write-runbook", "write-integration", "write-readme",
                   "conditional rule", "time origin", "verification limits",
                   "file + full signature", "returns via defaults and guards",
                   "Scope negative results to searches run", "active code"):
        assert (marker in raw.decode()) == modules
    # A direct read-only fix may never select the hypothetical solution workflow.
    regression = ("Check code before asking. Bounds, even read-only: tabulate regression inputs, "
                  "current vs expected before/at/after.")
    assert raw.decode().splitlines().count(regression) == int(modules)
    assert b"run_subagent" not in raw


@pytest.mark.parametrize("groups", [("parallel",), ("modules",), ("parallel", "modules")])
def test_copilot_project_guidance_is_shared_but_scopes_jetbrains_rules(tmp_path, groups):
    tools = [tool for group in groups for tool in GROUPS[group]]
    guides = set()
    for host in ("copilot-jetbrains", "copilot-vscode", "copilot-cli"):
        selection = {"mcp_surface": "copilot-global"} if host == "copilot-vscode" else {}
        plan = _prepare(tmp_path, host, "project", tools=tools, **selection)
        assert not plan.conflicts
        guides.add(_single(plan, "instructions")[1])
    [guide] = guides
    assert len(guide.replace(b"\n", b"\r\n")) <= 4096
    before, local = guide.split(b"### JetBrains\n")
    specific, shared = local.split(b"### Shared\n")
    assert b".github/skills/<name>/SKILL.md" in specific
    assert (b"selection_id=selection" in specific) == ("modules" in groups)
    assert shared.startswith(COPILOT_DELEGATION.encode()) and b"AAG:BEGIN" in before


@pytest.mark.parametrize("host", TARGETS)
@pytest.mark.parametrize("scope", ["user", "project"])
def test_projects_all_canonical_skills_with_the_actual_host_surface(tmp_path, host, scope):
    selection = {"mcp_surface": "copilot-global"} if host == "copilot-vscode" else {}
    surface = {"surface": "copilot-global"} if selection else {}
    result = _prepare(tmp_path, host, scope, **selection)
    assert not list(tmp_path.iterdir())
    assert not result.assisted
    assert result.mcp_check == {"status": "missing", "entry": "aag", "differences": ["entry"], **surface}
    _materialize(result)
    instructions_path, instructions = _single(result, "instructions")
    mcp_path, mcp = _single(result, "mcp")
    workspace = tmp_path / "orçamento"
    assert not mcp_path.is_relative_to(workspace)
    assert instructions_path.is_relative_to(workspace) == (scope == "project")
    assert str(tmp_path).encode() not in instructions
    assert packs.skill_guidance(scope) in instructions.decode()
    assert instructions.count(b"name each subagent") == int(host.startswith("copilot-"))
    project_fallback = host.startswith("copilot-") and scope == "project"
    assert instructions.count(b".github/skills/<name>/SKILL.md") == int(project_fallback)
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
        if project_fallback:
            template = next(part for part in instructions.decode().split("`") if "<name>" in part)
            assert workspace / template.replace("<name>", name) == root / "SKILL.md"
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
        assert server["type"] == ("local" if host == "copilot-cli" else "stdio")
    again = _prepare(tmp_path, host, scope, **selection)
    assert not again.conflicts
    assert again.mcp_check == {"status": "match", "entry": "aag", "differences": [], **surface}
    assert result.targets == again.targets
    assert "mcp_restart_required" not in again.diagnostics


def test_jetbrains_profile_scope_and_unverifiable_destination(tmp_path):
    project = _prepare(tmp_path, scope="project")
    check = project.instruction_check
    assert check["instructions_kind"] == check["instructions_scope"] == "project"
    assert "instructions_global" not in check
    assert Path(check["instructions_file"]) == tmp_path / "orçamento/.github/copilot-instructions.md"
    custom = tmp_path / "private/guide.md"

    def denied(path):
        if path == custom:
            raise PermissionError
        return _read(path)

    blocked = _prepare(tmp_path, instructions_file=custom, read=denied)
    assert blocked.instruction_check["instructions_state"] == "unverified"
    assert blocked.instruction_check["instructions_kind"] == "custom"
    assert "instructions_unreadable" in blocked.conflicts
    assert not any(kind == "instructions" for _, _, kind in blocked.targets)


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
                b"Updated guide\r\n\r\n" + COPILOT_DELEGATION.encode()
                + b"\r\n<!-- AAG:END -->\r\n" + tail)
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
    tmp_path = tmp_path / "private"  # Also exercise the macOS temporary path component on other runners.
    before = (b'\xef\xbb\xbf{\r\n  "other": true, "servers" : {"stock": '
              b'{ "command": "tool", "env": {"KEY":"stock-token-CANARY-91"} }} , "unicode": "\\u1234"\r\n}')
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
    secret = b"stock-token-CANARY-91"
    assert secret in after and secret.decode() not in str(updated.assisted)
    assert updated.mcp_check == {"status": "mismatch", "entry": "aag", "differences": ["command"]}
    undo = prepare_mcp_undo(merged, after, "aag")
    assert secret.decode() not in json.dumps(undo)
    assert restore_mcp(after, undo) == merged
    assert restore_mcp(after.replace(secret, b"later"), undo) == merged.replace(secret, b"later")


@pytest.mark.parametrize(("change", "status", "fields"), [
    ({"disabled": True}, "disabled", ["enabled"]),
    ({"enabled": False}, "disabled", ["enabled"]),
    ({"enabled": 0}, "conflict", ["enabled"]),
    ({"enabled": True, "disabled": False}, "match", []),
    ({"type": "http", "url": "secret-url"}, "conflict", ["type"]),
    ({"env": {"KEY": "secret-env"}}, "conflict", ["entry"]),
    ({"command": "secret-command", "args": ["secret-args"]}, "mismatch", ["args", "command"]),
    ({"args": [None]}, "conflict", ["args"]),
])
def test_mcp_check_never_projects_received_values(tmp_path, change, status, fields, capsys, caplog):
    path, raw = _single(_prepare(tmp_path, profile="work"), "mcp")
    document = json.loads(raw)
    document["servers"]["aag-work"].update(change)
    document["servers"]["secret-server"] = {"command": "secret-tool", "env": {"KEY": "secret"}}
    content = json.dumps(document).encode()
    _put(path, content)
    result = _prepare(tmp_path, profile="work")
    assert result.mcp_check == {"status": status, "entry": "aag-work", "differences": fields}
    assert "secret" not in repr(result) + repr(capsys.readouterr()) + caplog.text
    if status == "match":
        assert _single(result, "mcp")[1] == content
    else:
        assert result.conflicts and "mcp_editor_required" in result.diagnostics
        assert not any(k == "mcp" for _, _, k in result.targets)
    assert path.read_bytes() == content


@pytest.mark.parametrize("before", [
    None, b"{}", b'{ "servers" : {  } }',
    b'\xef\xbb\xbf{\r\n "secret-key": "secret-value"\r\n}\r\n',
    b'{"ser\\u0076ers": {"tool":{"env":{"KEY":"secret-value"}}  } , "other":true}',
])
def test_mcp_rollback_only_removes_the_managed_profile(tmp_path, before):
    path = tmp_path / "ide/mcp.json"
    if before is not None:
        _put(path, before)
    _, after = _single(_prepare(tmp_path, profile="first"), "mcp")
    undo = prepare_mcp_undo(before, after, "aag-first")
    assert "secret" not in json.dumps(undo)
    assert restore_mcp(after, undo) == before
    _put(path, after)
    _, later = _single(_prepare(tmp_path, profile="second", args=["mcp", "--window", "other"]), "mcp")
    restored = restore_mcp(later, undo)
    expected = json.loads(later)
    del expected["servers"]["aag-first"]
    assert json.loads(restored) == expected
    assert restored.startswith(b"\xef\xbb\xbf") == after.startswith(b"\xef\xbb\xbf")
    for changed in (later.replace(b'"one"', b'"two"'), later.replace(b'"one"', b' "one"'),
                    b'{"servers":{},"servers":{}}', b"malformed secret"):
        with pytest.raises(GovernanceError) as failure:
            restore_mcp(changed, undo)
        assert failure.value.code == "rollback_conflict"
        assert "secret" not in str(failure.value)


@pytest.mark.parametrize("before", [
    None, b"", b"# secret-comment", b'# keep\r\n[mcp_servers.stock]\r\ncommand = "secret"\r\n',
])
def test_mcp_toml_rollback_does_not_save_or_replace_other_tables(tmp_path, before):
    path = tmp_path / "user/.codex/config.toml"
    if before is not None:
        _put(path, before)
    _, after = _single(_prepare(tmp_path, "codex"), "mcp")
    undo = prepare_mcp_undo(before, after, "aag", toml=True)
    assert "secret" not in json.dumps(undo)
    assert restore_mcp(after, undo) == before
    later = b'[mcp_servers.more]\r\ncommand = "secret-later"\r\n'
    assert restore_mcp(after + later, undo).endswith(later)
    _put(path, after)
    _, changed = _single(_prepare(tmp_path, "codex", command=str(tmp_path / "new/aag"),
                                  owned=lambda p: p == path), "mcp")
    update = prepare_mcp_undo(after, changed, "aag", toml=True)
    assert "secret" not in json.dumps(update)
    assert restore_mcp(changed + later, update) == after + later
    with pytest.raises(GovernanceError):
        restore_mcp(changed + b'enabled = false\n', update)


def test_non_reversible_update_is_refused_during_projection(tmp_path):
    path = tmp_path / "ide/mcp.json"
    before = b'{"servers":{"aag":{"command":"secret","args":["secret"]}}}'
    _put(path, before)
    result = _prepare(tmp_path, owned=lambda p: p == path)
    assert result.mcp_check["status"] == "conflict"
    assert "mcp_entry_conflict" in result.conflicts
    assert not any(k == "mcp" for _, _, k in result.targets)
    assert "secret" not in repr(result)
    assert path.read_bytes() == before


def test_malformed_toml_is_assisted_without_disclosing_input(tmp_path):
    path = tmp_path / "user/.codex/config.toml"
    _put(path, b'[mcp_servers.secret\ncommand = "secret"')
    result = _prepare(tmp_path, "codex")
    assert result.mcp_check == {"status": "invalid_toml", "entry": "aag", "differences": ["format"]}
    assert "mcp_editor_required" in result.diagnostics and "secret" not in repr(result)
    assert not any(k == "mcp" for _, _, k in result.targets)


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
    for result, status in [(_prepare(root), "invalid_json"),
                           (_prepare(root, mcp_file=None), "unknown_target")]:
        assert result.mcp_check["status"] == status
        assert "mcp_editor_required" in result.diagnostics
        assert not any(kind == "mcp" for _, _, kind in result.targets)
        assert json.loads(result.assisted["mcp"]) == {"servers": {"aag": {
            "command": str(root / "program files/aag.exe"),
            "args": ["--workspace", str(root / "orçamento"), "mcp", "--window", "one",
                     "--skill-scope", "user"],
        }}}
        assert path.read_bytes() == original


def test_jsonc_requires_editor_for_edits_and_only_checks_strict_json(tmp_path):
    path = tmp_path / "ide/mcp.jsonc"
    result = _prepare(tmp_path, mcp_file=path)
    assert result.mcp_check["status"] == "missing"
    assert "mcp_editor_required" in result.diagnostics
    assert not any(k == "mcp" for _, _, k in result.targets)
    raw = result.assisted["mcp"].encode()
    _put(path, raw)
    valid = _prepare(tmp_path, mcp_file=path)
    assert _single(valid, "mcp")[1] == raw
    assert valid.mcp_check["status"] == "match"
    _put(path, b"// secret-comment\n" + raw)
    assisted = _prepare(tmp_path, mcp_file=path)
    assert assisted.mcp_check["status"] == "invalid_json"
    assert "secret" not in repr(assisted)
    assert not any(k == "mcp" for _, _, k in assisted.targets)


@pytest.mark.parametrize("raw,status", [
    (None, "missing"), (b"", "invalid_json"), (b"{}", "missing"), (b'{"servers":{}}', "missing"),
    (b'{"servers":{"stock":{"env":{"KEY":"stock-token-CANARY-91"}}}}', "missing"),
    (b'// stock-token-CANARY-91\n{"servers":{}}', "invalid_json"),
])
def test_vscode_local_only_offers_an_editor_snippet(tmp_path, raw, status):
    path = tmp_path / "profile/mcp-config.json"
    if raw is not None:
        _put(path, raw)
    result = _prepare(tmp_path, "copilot-vscode", mcp_file=path, mcp_surface="vscode-local")
    assert result.mcp_check["status"] == status and result.mcp_check["surface"] == "vscode-local"
    assert "mcp_editor_required" in result.diagnostics and not result.conflicts
    assert result.mcp_proposal is None and not any(k == "mcp" for _, _, k in result.targets)
    assert _read(path) == raw and "stock-token-CANARY-91" not in repr(result)
    snippet = json.loads(result.assisted["mcp"])
    assert set(snippet) == {"servers"} and set(snippet["servers"]) == {"aag"}
    assert set(snippet["servers"]["aag"]) == {"command", "args"}


def test_vscode_never_infers_surface_from_a_path_or_a_previous_projection(tmp_path):
    path = tmp_path / "arbitrary/mcp.json"
    options = dict(host="copilot-vscode", mcp_file=path)
    local = _prepare(tmp_path, **options, mcp_surface="vscode-local")
    global_ = _prepare(tmp_path, **options, mcp_surface="copilot-global")
    assert json.loads(global_.mcp_proposal)["mcpServers"]["aag"]["type"] == "stdio"
    for raw in (None, b"{}", global_.mcp_proposal.encode(), local.assisted["mcp"].encode()):
        if raw is not None:
            _put(path, raw)
        unknown = _prepare(tmp_path, **options)
        assert unknown.mcp_check["status"] == "unknown_target" and unknown.mcp_check["surface"] == "unknown"
        assert "mcp_surface_required" in unknown.diagnostics and "mcp" not in unknown.assisted
        assert unknown.mcp_proposal is None and not any(k == "mcp" for _, _, k in unknown.targets)
        assert _read(path) == raw
    for expected, wrong, snippet in [
        ("copilot-global", "vscode-local", global_.mcp_proposal),
        ("vscode-local", "copilot-global", local.assisted["mcp"]),
    ]:
        _put(path, snippet.encode())
        assert _prepare(tmp_path, **options, mcp_surface=expected).mcp_check["status"] == "match"
        mismatch = _prepare(tmp_path, **options, mcp_surface=wrong)
        assert mismatch.mcp_check["status"] == "conflict" and "mcp_format_mismatch" in mismatch.conflicts
        assert mismatch.mcp_proposal is None and "mcp" not in mismatch.assisted
        assert not any(k == "mcp" for _, _, k in mismatch.targets)


def test_vscode_no_file_or_jsonc_never_redirects_local_to_global(tmp_path):
    default = tmp_path / "user/.copilot/mcp-config.json"
    _put(default, b'{"mcpServers":{"stock":{"command":"stock-token-CANARY-91"}}}')
    for surface in (None, "vscode-local"):
        result = _prepare(tmp_path, "copilot-vscode", mcp_surface=surface)
        assert result.mcp_check["status"] == "unknown_target"
        assert result.mcp_proposal is None and not any(k == "mcp" for _, _, k in result.targets)
    for surface, group in (("copilot-global", "mcpServers"), ("vscode-local", "servers")):
        path = tmp_path / "profile/mcp.jsonc"
        _put(path, b"{}")
        result = _prepare(tmp_path, "copilot-vscode", mcp_surface=surface, mcp_file=path)
        assert group in json.loads(result.assisted["mcp"]) and result.mcp_proposal is None
        assert not any(k == "mcp" for _, _, k in result.targets)
    with pytest.raises(GovernanceError, match="VS Code"):
        _prepare(tmp_path, "copilot-jetbrains", mcp_surface="copilot-global")


def test_project_and_user_conflict_and_no_private_fields_in_shared_path(tmp_path):
    _put(tmp_path / "orçamento/.mcp.json", b'{"mcpServers":{"aag":{}}}')
    assert "mcp_scope_conflict" in _prepare(tmp_path, "copilot-vscode", mcp_surface="copilot-global").conflicts
    with pytest.raises(GovernanceError, match="private"):
        _prepare(tmp_path, scope="project", mcp_file=tmp_path / "orçamento/launch.json")
    with pytest.raises(GovernanceError):
        _prepare(tmp_path, skills_dir=tmp_path / "orçamento/other")
    assert "mcp_invalid_arguments" in _prepare(tmp_path, args=["mcp", None]).conflicts


def test_vscode_agent_receipt_rechecks_competing_sources_before_publish_and_restore(tmp_path, capsys, monkeypatch):
    from aag.application.service import GovernanceService
    from aag.interfaces.cli import main

    for key in ("AAG_CONFIG_FILE", "AAG_RUNTIME_DIR"):
        monkeypatch.delenv(key, raising=False)
    workspace, home, tools = (tmp_path.resolve() / name for name in ("project", "home", "tools"))
    workspace.mkdir()
    home.mkdir()
    config = tools / "config/config.toml"
    _put(config, b"runtime_dir='../runtime'\n[mcp]\ncapabilities=['parallel','modules']\n")
    host = "copilot-vscode"
    global_mcp = home / "mcp.json"

    def onboard(action, *args):
        flags = ["--workspace", workspace, "onboard", action, "--home", tools, "--user-home", home,
                 "--scope", "project", "--host", host, "--root", workspace, "--window", "pilot",
                 "--mcp-file", global_mcp, "--mcp-surface", "copilot-global", *args]
        assert main(list(map(str, flags))) == 0
        return json.loads(capsys.readouterr().out)

    plan = onboard("plan")
    receipt = onboard("apply", "--authorize", "--admit", "--plan-digest", plan["plan_digest"])
    original = global_mcp.read_bytes()
    service = GovernanceService(workspace, tools / "runtime", config)

    def change(action="enable", **options):
        return service.modules("project").change(action, **options)

    params = dict(host=[host], selectors=["aag-agents/aag-investigator"], mcp_run=receipt["run_id"])
    modules = service.modules("project")
    preview = modules.change("enable", **params)
    agent = Path(preview["hosts"][0]["path"])
    local = workspace / ".vscode/mcp.json"
    _put(local, b'{"servers":{"AAG":{}}}')
    with pytest.raises(GovernanceError) as changed:
        modules.files.recheck()
    assert changed.value.code == "onboarding_changed"
    for confirm in (None, preview["plan_digest"]):
        with pytest.raises(GovernanceError) as conflict:
            change(**params, confirm=confirm)
        assert conflict.value.code == "mcp_scope_conflict" and not agent.exists()

    local.write_bytes(b'{"servers":{"other":{}}}')
    assert change(**params, confirm=change(**params)["plan_digest"])["status"] == "applied"
    assert agent.exists()
    _put(workspace / ".mcp.json", b'{"mcpServers":{"aag":{}}}')
    withdrawn = change(host=[], confirm=change(host=[])["plan_digest"])
    assert not agent.exists()
    undo = change("rollback", run_id=withdrawn["run_id"])
    with pytest.raises(GovernanceError) as stale:
        change("rollback", run_id=withdrawn["run_id"], confirm=undo["plan_digest"])
    assert stale.value.code == "mcp_scope_conflict"
    assert not agent.exists() and global_mcp.read_bytes() == original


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
