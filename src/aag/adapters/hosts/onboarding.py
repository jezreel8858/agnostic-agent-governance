"""Read-only host projection. The onboarding journal owns all writes and recovery."""

import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from aag.contracts.capabilities import tool_names
from aag.domain.errors import GovernanceError
from aag.domain.scope import validate_relative_target
from aag.domain.skill_admission import check_skill_id
from aag.packs import load_manifest, projected_name, read_pack_file

from .capabilities import TARGETS
from .inspection import check_inventory
from .inventory import skills_root
from .managed_instructions import project_instructions
from .mcp_config import project_mcp


@dataclass
class HostProjection:
    targets: list[tuple[Path, bytes | None, str]] = field(default_factory=list, repr=False)
    conflicts: list[str] = field(default_factory=list)
    diagnostics: list[str] = field(default_factory=list)
    assisted: dict[str, str] = field(default_factory=dict)
    instruction_check: dict[str, str] = field(default_factory=dict)
    instructions_home: Path | None = None
    personal_status: dict[str, str] = field(default_factory=dict)
    skills: dict[str, str] = field(default_factory=dict)
    preserved: list[Path] = field(default_factory=list)
    mcp_check: dict = field(default_factory=dict)
    mcp_proposal: str | None = None


def _location(home: Path, variable: str, fallback: str) -> Path:
    # An explicitly selected alternate user root must not inherit the real
    # account's preferences. This also keeps offline staging self-contained.
    override = os.environ.get(variable) if home == Path.home() else None
    return Path(override) if override else home / fallback


def _directories(host: str, home: Path) -> tuple[Path, Path | None, Path | None]:
    if host == "codex":
        config = _location(home, "CODEX_HOME", ".codex")
        return home / ".agents/skills", config / "AGENTS.md", config / "config.toml"
    if host == "claude":
        config = _location(home, "CLAUDE_CONFIG_DIR", ".claude")
        mcp = home / ".claude.json" if config == home / ".claude" else None
        return config / "skills", config / "CLAUDE.md", mcp
    copilot = _location(home, "COPILOT_HOME", ".copilot")
    if host == "copilot-jetbrains":
        local = None
        if os.name == "nt":
            local = _location(home, "LOCALAPPDATA", "AppData/Local")
        elif sys.platform == "darwin":
            local = home / ".config"
        instructions = local / "github-copilot/intellij/global-copilot-instructions.md" if local else None
        # The official editor selects the active mcp.json, not a guessed
        # internal IntelliJ settings path.
        return home / ".copilot/skills", instructions, None
    return copilot / "skills", copilot / "copilot-instructions.md", copilot / "mcp-config.json"


def _canonical(manifest: dict, names: dict) -> dict[str, dict[str, str]]:
    resources = {}
    for item in manifest["skills"]:
        identity = item["id"]
        name = names[identity]
        files = {}
        for source in [item["path"], *item.get("references", [])]:
            relative = source.removeprefix(f"skills/{identity}/")
            text = read_pack_file(source)
            if name != identity and relative == "SKILL.md":
                text = text.replace(f"name: {identity}\n", f"name: {name}\n", 1)
                text = text.replace("description: ", "description: Only in an AAG-governed workspace. ", 1)
                # Only references to skills are projected. Leave role IDs,
                # workflow names, examples and relative reference paths intact.
                for key, projected in names.items():
                    text = text.replace(f"follow `{key}`", f"follow `{projected}`")
            files[relative] = text
        resources[name] = files
    return resources


def _skills(result: HostProjection, scope: str, root: Path, alternatives: set[Path],
            read, owned, external: dict, previous=()) -> None:
    manifest = load_manifest()
    result.skills = {s["id"]: projected_name(s["id"], scope) for s in manifest["skills"]}
    resources = _canonical(manifest, result.skills)
    if external and scope != "project":
        result.conflicts.append("external_skill_scope")
        return
    personal = {projected_name(name, "user") for name in result.skills}
    for name, (version, texts) in sorted(external.items()):
        if name in resources or name in personal or version["skill_id"] != name:
            result.conflicts.append("skill_id_collision")
            return
        check_skill_id(name)
        resources[name] = texts
    # Only an installer receipt can nominate an obsolete resource. Unexpected
    # files remain conflicts, even inside an otherwise managed skill.
    retired = {}
    for old in previous:
        path = Path(old)
        if path.is_relative_to(root):
            name, *parts = path.relative_to(root).parts
            relative = "/".join(parts)
            validate_relative_target(relative)
            if relative not in resources.setdefault(name, {}) and read(path) is not None:
                retired.setdefault(name, []).append(relative)
    for name, files in resources.items():
        directory = root / name
        start, prior_conflicts = len(result.targets), len(result.conflicts)
        for relative, content in files.items():
            validate_relative_target(relative)
            path = directory / relative
            current = read(path)
            expected = content.encode()
            kind = "skill" if relative == "SKILL.md" else "reference"
            if current is None:
                result.diagnostics.append(f"{kind}_missing")
            elif current != expected and (name in external or not owned(path)):
                result.conflicts.append(f"{kind}_collision")
                continue
            result.targets.append((path, expected, kind))
        obsolete = retired.get(name, [])
        for relative in obsolete:
            path = directory / relative
            if not owned(path):
                result.conflicts.append("skill_directory_conflict")
                continue
            result.targets.append((path, None, "skill" if relative == "SKILL.md" else "reference"))
        # Only enumerate known skill directories, never siblings, unrelated
        # project files or arbitrary subtrees supplied by an installed skill.
        try:
            check_inventory(directory, {**files, **dict.fromkeys(obsolete)}, ".")
        except GovernanceError:
            result.conflicts.append("skill_directory_conflict")
        if len(result.conflicts) != prior_conflicts:
            # A skill and its references form a unit. Never patch part of a
            # customized or third-party skill even if other files are missing.
            del result.targets[start:]
            result.preserved.append(directory)
        if name not in external:
            for other in sorted(alternatives - {root}):
                existing = read(other / name / "SKILL.md")
                if existing is not None:
                    if existing == files["SKILL.md"].encode():
                        result.diagnostics.append("skill_duplicate")
                    else:
                        result.diagnostics.append("skill_version_conflict")


def personal_skills(hosts: list[str], home: Path, read, owned, previous=()) -> HostProjection:
    """Bootstrap only personal skills. No anchor, external selection or server."""
    if any(host not in TARGETS for host in hosts):
        raise GovernanceError("invalid_host_profile", "Select a supported personal host")
    result = HostProjection()
    # Multiple Copilot surfaces normally share a single personal directory.
    roots = {_directories(host, home)[0] for host in hosts}
    for root in sorted(roots):
        if not root.is_relative_to(home) or root == home:
            raise GovernanceError("unsafe_host_path", "Use onboarding for a custom directory outside the profile")
        _skills(result, "user", root, roots, read, owned, {}, previous)
    for host in hosts:
        root = _directories(host, home)[0]
        count = sum(directory.parent == root for directory in result.preserved)
        result.personal_status[host] = "conflict" if count else "prepared"
    return result


def project_host(
    host: str, scope: str, workspace: Path, home: Path, skills_dir: Path | None,
    instructions_file: Path | None, mcp_file: Path | None, command: str, args: list[str],
    read: Callable[[Path], bytes | None], *, owned: Callable[[Path], bool] = lambda _: False,
    profile: str = "default", external: dict | None = None, tools: list[str] | None = None,
    mcp_surface: str | None = None,
    saved_instructions: Callable[[Path], Path | None] | None = None,
    owned_instructions: Callable[[Path], bool] | None = None,
    tracks_instructions: Callable[[Path], bool] = lambda _: False,
) -> HostProjection:
    """Project the selected surface. Only operator-verified external selections may enter."""
    result = HostProjection()
    if (host not in TARGETS or scope not in ("user", "project")
            or not re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", profile)):
        raise GovernanceError("invalid_host_profile", "Select a supported host, scope and profile.")
    personal, instructions, config = _directories(host, home)
    if host == "copilot-jetbrains" and scope == "user":
        result.instructions_home = home
        if instructions_file is None and saved_instructions:
            instructions_file = saved_instructions(home)
    if host == "copilot-vscode" and mcp_surface != "copilot-global":
        # Only Copilot Global has a deterministic default in the Copilot home.
        config = None
    project = workspace / skills_root(host)
    if scope == "project":
        instructions = workspace / {
            "codex": "AGENTS.md", "claude": "CLAUDE.md",
        }.get(host, ".github/copilot-instructions.md")
    root = skills_dir or (personal if scope == "user" else project)
    default_instructions = instructions
    instructions = instructions_file or default_instructions
    config = mcp_file or config
    for path in (home, workspace, root, instructions, config):
        if path is not None and (not path.is_absolute() or ".." in path.parts or ".git" in path.parts):
            raise GovernanceError("unsafe_host_path", "Select direct absolute host paths.")
    config_types = {".toml"} if host == "codex" else {".json", ".jsonc"}
    if (root.is_relative_to(workspace) != (scope == "project")
            or scope == "project" and root != project
            or instructions and (instructions.is_relative_to(workspace) != (scope == "project")
                                 or instructions.suffix.lower() != ".md")
            or config and (config.is_relative_to(workspace) or config.suffix.lower() not in config_types)):
        raise GovernanceError("host_scope_mismatch", "Use private MCP settings and scoped host files.")
    from aag.adapters.storage.paths import private_path

    for path in ([root, instructions, config] if scope == "user" else [config]):
        if path:
            private_path(path)
    if host == "codex" and instructions_file is None:
        override = instructions.with_name("AGENTS.override.md")
        if (read(override) or b"").strip():
            instructions = override
    alternatives = {personal, project}
    if host.startswith("copilot-"):
        alternatives.update({base / directory for base in (home, workspace)
                             for directory in (".claude/skills", ".agents/skills")})
    if root not in {personal, project}:
        result.diagnostics.append("skill_location_confirmation_required")
    _skills(result, scope, root, alternatives, read, owned, external or {})
    check = result.instruction_check
    check.update(instructions_scope=scope, instructions_state="unverified")
    if result.instructions_home:
        global_file = home / ".copilot/copilot-instructions.md"
        check["instructions_global"] = str(global_file)
        if default_instructions:
            check["instructions_default"] = str(default_instructions)
        if instructions_file is not None:
            if instructions != default_instructions:
                result.diagnostics.append("instructions_destination_differs")
        elif default_instructions != global_file:
            # Presence is evidence of ambiguity only. Never copy from this file
            # or silently choose it over the historical personal destination.
            try:
                private_path(global_file)
                alternative = read(global_file) is not None
            except (OSError, GovernanceError):
                alternative = True
            if alternative:
                result.conflicts.append("instructions_destination_required")
                instructions = None
    check["instructions_kind"] = ("custom" if instructions_file and instructions != default_instructions
                                  else "project" if scope == "project" else "personal")
    if instructions is not None:
        check["instructions_file"] = str(instructions)
    selected_tools = tools if tools is not None else tool_names()
    project_instructions(result, host, scope, profile, workspace, instructions, read,
                         owned_instructions or owned, tracks_instructions, modules="module_read" in selected_tools)
    project_mcp(result, host, profile, workspace, config, command, args,
                selected_tools, read, owned, surface=mcp_surface)
    result.conflicts = sorted(set(result.conflicts))
    result.diagnostics = sorted(set(result.diagnostics))
    return result
