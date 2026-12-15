"""Deterministic, non-destructive host configuration bundles for manual review."""

from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path
from typing import Any

from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest
from aag.packs import load_manifest, read_pack_file

from .capabilities import compatibility_report

_COPILOT_TOOLS = [
    "prepare", "run_status", "execute", "reconcile",
    "task_prepare", "task_status", "task_execute", "task_reconcile",
    "consultation_prepare", "consultation_status", "consultation_execute",
    "consultation_reconcile", "consultation_verify",
    "plan_register", "plan_status", "plan_record",
]


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"


def _toml_string(value: str) -> str:
    # A JSON string is valid TOML basic-string syntax for these values.
    return json.dumps(value, ensure_ascii=False)


def _skills_root(target: str) -> str:
    return {"codex": ".agents/skills", "claude": ".claude/skills"}.get(target, ".github/skills")


def _external(target: str, selected: dict) -> tuple[list[dict], dict[str, str]]:
    canonical = {item["id"] for item in load_manifest()["skills"]}
    records, files = [], {}
    for name, (version, texts) in sorted(selected.items()):
        if name in canonical:
            raise GovernanceError("skill_id_collision", "Cannot replace a canonical skill")
        source = version["source"]
        if source["kind"] == "filesystem":
            source = {"kind": "filesystem", "identity": canonical_digest(source)}
        records.append({
            "skill_id": name, "digest": canonical_digest(version), "source": source,
            **{key: version[key] for key in ("source_revision", "source_digest", "curated_digest",
                                             "admission_policy_version", "license")},
        })
        for path, content in texts.items():
            files[f"{_skills_root(target)}/{name}/{path}"] = content
    return records, files


def _render(
    target: str, report: dict[str, Any], args: list[str], launch_notes: str, *,
    ecosystem: bool = False, external: dict | None = None,
) -> dict[str, str]:
    manifest = load_manifest()
    instructions = read_pack_file(manifest["instructions"])
    instruction_source = f"aag.packs/{manifest['id']}/{manifest['instructions']}"
    canonical_header = f"<!-- AAG projection; canonical source: {instruction_source} -->\n\n"
    files: dict[str, str] = {}
    source_digests = {
        manifest["instructions"]: hashlib.sha256(instructions.encode()).hexdigest(),
        "manifest.json": hashlib.sha256(read_pack_file("manifest.json").encode()).hexdigest(),
    }
    skills_root = _skills_root(target)
    refs = []
    for skill in manifest["skills"]:
        for source in [skill["path"], *skill.get("references", [])]:
            content = read_pack_file(source)
            files[f"{skills_root}/{source.removeprefix('skills/')}"] = content
            source_digests[source] = hashlib.sha256(content.encode()).hexdigest()
        path = f"{skills_root}/{skill['id']}/SKILL.md"
        refs.append(f"- `{skill['id']}`: `{path}`")
    projected_instructions = (
        canonical_header + instructions.rstrip() + "\n\n## Projected skills\n\n"
        + "\n".join(refs) + "\n"
    )
    guidance = "AGENTS.md" if target in {"codex", "claude"} else ".github/copilot-instructions.md"
    reviewer_instructions = (
        f"Follow {guidance} and use {skills_root}/code-review/SKILL.md "
        "for the selected targets. Review only.\n"
    )
    launch = {"command": "aag", "args": args}
    if target == "codex":
        files["AGENTS.md"] = projected_instructions
        files[".codex/config.toml"] = (
            "# AAG artifact: review and merge; never overwrite existing configuration.\n"
            "[mcp_servers.aag]\ncommand = \"aag\"\nargs = "
            + "[" + ", ".join(_toml_string(arg) for arg in args) + "]\n"
        )
        files[".codex/agents/aag-reviewer.toml"] = (
            'name = "aag-reviewer"\n'
            'description = "Review explicit source targets using the canonical AAG code-review skill."\n'
            "developer_instructions = " + _toml_string(reviewer_instructions) + "\n\n"
            "# Permissions and MCP are inherited; this profile is not an isolated sandbox.\n"
            "[features]\nshell_tool = false\napps = false\nplugins = false\n"
            "request_permissions_tool = false\n"
        )
    elif target == "claude":
        files["AGENTS.md"] = projected_instructions
        files["CLAUDE.md"] = "<!-- AAG projection: explicit canonical instruction import. -->\n\n@AGENTS.md\n"
        files[".mcp.json"] = _json({"mcpServers": {"aag": {"type": "stdio", **launch}}})
        files[".claude/agents/aag-reviewer.md"] = (
            "---\nname: aag-reviewer\n"
            "description: Review explicit source targets with the canonical AAG code-review skill.\n"
            "tools: Read, Grep, Glob\npermissionMode: plan\n---\n\n" + reviewer_instructions
        )
    else:
        files[".github/copilot-instructions.md"] = projected_instructions
        files[".github/agents/aag-reviewer.agent.md"] = (
            "---\nname: aag-reviewer\n"
            "description: Review explicit source targets with the canonical AAG code-review skill.\n"
            'tools: ["read", "search"]\n---\n\n' + reviewer_instructions
        )
        if target in {"copilot-cli", "copilot-vscode"}:
            vscode = target == "copilot-vscode"
            path = ".mcp.json" if vscode else ".github/mcp.json"
            tools = _COPILOT_TOOLS
            if ecosystem:
                path = "mcp-config.json"
                tools = [*tools, "ecosystem_projects", "ecosystem_plan_status"]
            files[path] = _json({
                "mcpServers": {"aag": {"type": "stdio" if vscode else "local",
                                       **launch, "tools": tools}},
            })
        else:
            # JetBrains supplies its own configuration editor. This is an import
            # snippet, not an assertion that a repository path is auto-discovered.
            files["jetbrains-mcp.json"] = _json({"servers": {"aag": launch}})
    files["compatibility.json"] = _json(report)
    files["BUNDLE.md"] = (
        "# AAG host artifact bundle\n\n"
        f"Target: `{target}`. {launch_notes}\n\n"
        "Review these files before manually merging the desired entries into host configuration. "
        "Guidance and skills work without an agent profile or server. Keep the relative "
        "references with each skill. For MCP, install `agnostic-agent-governance[mcp]` "
        "in the environment providing the `aag` command.\n\n"
        "Existing files are never overwritten. A changed bundle requires a new output directory "
        "or an explicit manual merge. No hook is installed, no host is launched, and no global "
        "configuration is edited by rendering. JetBrains' `jetbrains-mcp.json` is a snippet for "
        "the IDE's Add MCP Tools editor.\n\n"
        "Instructions are cooperative guidance. MCP controls only calls through the AAG service; "
        "native tools and a full shell remain outside that boundary. The service exposes no "
        "approval tool. The operator's local approval path requires the exact prepared digest. "
        "For bounded changes, prepare the task with `task_prepare`, review the frozen proposal, "
        "and obtain operator approval for its explicit revision and proposal digest before "
        "`task_execute`. Inspect `task_status` for completion and current verification; use "
        "`task_reconcile` after an uncertain outcome. The `aag-reviewer` profile remains for "
        "review; use the host's implementation mode with the AAG MCP tools for execution. "
        "Profiles do not establish a separate sandbox. Review `compatibility.json` for the "
        "host, surface, version, OS, per-operation evidence and remaining limits.\n\n"
        "Consultations require a compatible provider and source catalog configured by the operator. "
        "Their results remain consultative_only and do not replace local checks or approval.\n\n"
        "Native session qualification requires evidence from the actual host.\n"
    )
    provenance = {}
    if external:
        records, resources = _external(target, external)
        files.update(resources)
        provenance["external_skills"] = records
    files["bundle-manifest.json"] = _json({
        **provenance,
        "schema_version": "1", "generator": "aag", "target": target,
        "pack": {"id": manifest["id"], "version": manifest["version"]},
        "canonical_source_sha256": source_digests,
        "generated_file_sha256": {path: hashlib.sha256(content.encode()).hexdigest()
                                  for path, content in sorted(files.items())},
    })
    return files


def _redirected(path: Path) -> bool:
    if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
        return True
    try:
        attributes = getattr(path.lstat(), "st_file_attributes", 0)
    except (FileNotFoundError, NotADirectoryError):
        return False
    # Windows junctions and other reparse points are not necessarily symlinks.
    return bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _conflict(path: Path, expected: bytes) -> bool:
    # Check ancestors first, including a redirected parent of the staging root.
    for current in reversed(path.parents):
        if _redirected(current) or (current.exists() and not current.is_dir()):
            return True
    if _redirected(path):
        return True
    if path.exists():
        if not path.is_file() or path.stat().st_nlink != 1:
            return True
        with path.open("rb") as stream:
            return stream.read(len(expected) + 1) != expected
    return False


def project_bundle(
    workspace: Path,
    target: str,
    output: Path,
    *,
    host_version: str = "unknown",
    os_name: str | None = None,
    runtime_dir: Path | None = None,
    config_file: Path | None = None,
    external: dict | None = None,
) -> dict[str, Any]:
    """Render into explicit staging, preserving every differing existing file.

    Preflight catches conflicts before writing any files. Exclusive creation also
    prevents a concurrent writer's file from being overwritten. This is not a
    transaction against a malicious filesystem owner changing ancestor paths.
    """
    workspace = Path(workspace).expanduser().resolve()
    destination = Path(output).expanduser().absolute()
    if not workspace.is_dir():
        raise GovernanceError("invalid_workspace", "The workspace must be an existing directory.")
    if destination.resolve() == workspace:
        raise GovernanceError("staging_output_required", "Choose an explicit staging directory outside the workspace root.")
    report = compatibility_report(target, host_version, os_name)
    portable = target == "copilot-vscode"
    args = ["--workspace", "${AAG_WORKSPACE}" if portable else str(workspace)]
    if runtime_dir is not None:
        args += ["--runtime-dir", "${AAG_RUNTIME_DIR}" if portable
                 else str(Path(runtime_dir).expanduser().resolve())]
    if config_file is not None:
        args += ["--config", "${AAG_CONFIG_FILE}" if portable
                 else str(Path(config_file).expanduser().resolve())]
    notes = (
        "For VS Code with the Copilot harness, review the root `.mcp.json`. "
        "Set AAG_WORKSPACE and any referenced AAG_RUNTIME_DIR or AAG_CONFIG_FILE "
        "to absolute paths in the execution environment. Check expansion before use."
        if portable else
        f"Workspace: `{workspace}`. The MCP launch uses this absolute workspace and any "
        "supplied runtime/config paths. Regenerate after moving them. Keep these paths private."
    )
    files = _render(target, report, [*args, "mcp"], notes, external=external)
    return _stage(destination, report, files, external)


def ecosystem_bundle(
    ecosystem_id: str, target: str, output: Path, *, host_version: str = "unknown",
    runtime_dir: Path | None = None, config_file: Path,
    external: dict | None = None,
) -> dict[str, Any]:
    """Project one trusted launch without reading or enumerating consumer workspaces."""
    report = compatibility_report(target, host_version)
    args = ["--config", str(config_file), "--ecosystem", ecosystem_id]
    if runtime_dir is not None:
        args += ["--runtime-dir", str(runtime_dir)]
    for path in (config_file, runtime_dir):
        if path is not None and (not path.is_absolute() or "${" in str(path)):
            raise GovernanceError("invalid_launch_path", "Use absolute paths without variable expansion.")
    notes = (
        f"Ecosystem `{ecosystem_id}` uses one MCP entry. Keep its operator paths private. "
        "Review the executable and absolute arguments in the host's execution environment. "
        "Merge guidance and skills separately in each relevant repository. Use "
        "`ecosystem_projects` when needed and pass the selected `project_ref` to every "
        "project tool. Use `ecosystem_plan_status` with the shared document for cross-project progress."
    )
    if target in {"copilot-cli", "copilot-vscode"}:
        notes += " Review `mcp-config.json` for the Copilot user configuration."
    files = _render(target, report, [*args, "mcp"], notes, ecosystem=True, external=external)
    return _stage(Path(output).expanduser().absolute(), report, files, external)


def _check_extras(destination: Path, target: str, selected: dict) -> None:
    directory = destination / _skills_root(target)
    allowed = set(selected) | {item["id"] for item in load_manifest()["skills"]}
    if directory.exists():
        with os.scandir(directory) as entries:
            if any(item.name not in allowed for item in entries):
                raise GovernanceError("skill_bundle_conflict", "Unexpected sibling in skill directory")
    # Only inspect the two levels allowed in a selected skill. Never descend
    # into a preexisting script directory or interpret a path from a receipt.
    for name, (_, texts) in selected.items():
        root = destination / _skills_root(target) / name
        for directory in (root, root / "references"):
            if not directory.exists():
                continue
            if _redirected(directory) or not directory.is_dir():
                raise GovernanceError("skill_bundle_conflict", "Unexpected skill directory")
            with os.scandir(directory) as entries:
                for item in entries:
                    relative = Path(item.path).relative_to(root).as_posix()
                    if relative == "references" and any(k.startswith("references/") for k in texts):
                        continue
                    if relative not in texts:
                        raise GovernanceError("skill_bundle_conflict", "Undeclared skill file")


def verify_external(destination: Path, selected: dict, read_document) -> dict:
    """Trust the supplied selectors, not the installed file list or its digests."""
    path = destination / "bundle-manifest.json"
    if any(_redirected(p) for p in path.parents):
        raise GovernanceError("skill_bundle_conflict", "Indirect bundle directory")
    receipt = read_document(path)
    target = receipt.get("target")
    compatibility_report(target)
    records, files = _external(target, selected)
    hashes = receipt.get("generated_file_sha256")
    if (receipt.get("schema_version") != "1" or receipt.get("generator") != "aag"
            or receipt.get("external_skills") != records or not isinstance(hashes, dict)):
        raise GovernanceError("skill_bundle_mismatch", "Bundle does not match the requested versions")
    for name, content in files.items():
        data = content.encode()
        if (hashes.get(name) != hashlib.sha256(data).hexdigest()
                or _conflict(destination / name, data) or not (destination / name).is_file()):
            raise GovernanceError("skill_bundle_mismatch", f"Missing or modified resource: {name}")
    _check_extras(destination, target, selected)
    return {"status": "verified", "target": target, "external_skills": records}


def _stage(destination: Path, report: dict[str, Any], files: dict[str, str],
           external: dict | None = None) -> dict[str, Any]:
    encoded = {name: value.encode("utf-8") for name, value in sorted(files.items())}
    conflicts = [name for name, content in encoded.items()
                 if _conflict(destination / name, content)]
    result: dict[str, Any] = {
        "status": "conflict" if conflicts else "rendered", "target": report["target"],
        "output": str(destination), "written": [], "unchanged": [],
        "conflicts": conflicts, "compatibility": report,
    }
    if conflicts:
        return result
    if external:
        _check_extras(destination, report["target"], external)
    for name, content in encoded.items():
        path = destination / name
        if _conflict(path, content):
            result["status"] = "conflict"
            result["conflicts"].append(name)
            return result
        if path.exists():
            result["unchanged"].append(name)
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with path.open("xb") as stream:
                stream.write(content)
        except FileExistsError:
            result["status"] = "conflict"
            result["conflicts"].append(name)
            return result
        result["written"].append(name)
    return result
