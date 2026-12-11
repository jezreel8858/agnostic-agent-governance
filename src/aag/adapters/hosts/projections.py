"""Deterministic, non-destructive host configuration bundles for manual review."""

from __future__ import annotations

import hashlib
import json
import stat
from pathlib import Path
from typing import Any

from aag.domain.errors import GovernanceError
from aag.packs import load_manifest, read_pack_file

from .capabilities import compatibility_report


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"


def _toml_string(value: str) -> str:
    # A JSON string is valid TOML basic-string syntax for these values.
    return json.dumps(value, ensure_ascii=False)


def _render(
    workspace: Path, target: str, report: dict[str, Any],
    runtime_dir: Path | None, config_file: Path | None,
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
    skills_root = {
        "codex": ".agents/skills", "claude": ".claude/skills",
        "copilot-cli": ".github/skills", "copilot-jetbrains": ".github/skills",
    }[target]
    refs = []
    for skill in manifest["skills"]:
        content = read_pack_file(skill["path"])
        path = f"{skills_root}/{skill['id']}/SKILL.md"
        files[path] = content
        source_digests[skill["path"]] = hashlib.sha256(content.encode()).hexdigest()
        refs.append(f"- `{skill['id']}`: `{path}`")
    consultation_guidance = (
        "## Governed knowledge consultations\n\n"
        "When an external knowledge connection is configured, use `consultation_prepare` for the "
        "explicit question and source scope. The operator approves the returned run with "
        "`aag approve RUN_ID --digest DIGEST`; `consultation_execute` transmits only the authorized "
        "question and scope. Consult `consultation_status` or `consultation_reconcile` for known "
        "progress instead of resending an uncertain query.\n\n"
        "Use `consultation_verify` with proposed file coordinates and literal excerpts from an "
        "observed response to request a local evidence check. This reads existing sources, sends "
        "no new query and preserves consultative-only authority.\n\n"
        "The returned analysis has `authority: consultative_only`. Confirm decisive claims against "
        "the indicated source revision. Consultation success does not authorize a change, execute "
        "a software check or prove that a change is correct. Query permission does not include "
        "upload, deletion or sharing of sources.\n"
    )
    projected_instructions = (
        canonical_header + instructions.rstrip() + "\n\n" + consultation_guidance + "\n## Projected skills\n\n"
        + "\n".join(refs) + "\n"
    )
    reviewer_instructions = (
        instructions.rstrip() + "\n\nUse the code-review skill at "
        + f"{skills_root}/code-review/SKILL.md for the selected targets.\n\n" + consultation_guidance
    )
    args = ["--workspace", str(workspace)]
    if runtime_dir is not None:
        args += ["--runtime-dir", str(Path(runtime_dir).expanduser().resolve())]
    if config_file is not None:
        args += ["--config", str(Path(config_file).expanduser().resolve())]
    args += ["mcp"]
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
        if target == "copilot-cli":
            files[".github/mcp.json"] = _json({
                "mcpServers": {"aag": {"type": "local", **launch,
                                       "tools": ["prepare", "run_status", "execute", "reconcile",
                                                 "consultation_prepare", "consultation_status",
                                                 "consultation_execute", "consultation_reconcile",
                                                 "consultation_verify"]}},
            })
        else:
            # JetBrains supplies its own configuration editor. This is an import
            # snippet, not an assertion that a repository path is auto-discovered.
            files["jetbrains-mcp.json"] = _json({"servers": {"aag": launch}})
    files["compatibility.json"] = _json(report)
    files["BUNDLE.md"] = (
        "# AAG host artifact bundle\n\n"
        f"Target: `{target}`. Workspace: `{workspace}`.\n\n"
        "Review these files before manually merging the desired entries into host configuration. "
        "Install `agnostic-agent-governance[mcp]` in the environment providing the `aag` command. "
        "The MCP launch uses the absolute workspace and optional runtime/config paths recorded here. "
        "Regenerate this bundle when moving the workspace or changing that environment.\n\n"
        "Existing files are never overwritten. A changed bundle requires a new output directory "
        "or an explicit manual merge. No hook is installed, no host is launched, and no global "
        "configuration is edited by rendering. JetBrains' `jetbrains-mcp.json` is a snippet for "
        "the IDE's Add MCP Tools editor.\n\n"
        "Instructions are cooperative guidance. MCP controls only calls through the AAG service; "
        "native tools and a full shell remain outside that boundary. The service exposes no "
        "approval tool. The operator's local approval path requires the exact prepared digest. "
        "Profiles do not establish a separate sandbox. Review `compatibility.json` for the "
        "host, surface, version, OS, per-operation evidence and remaining limits.\n\n"
        "Consultation tools require an operator-configured optional external connection. "
        "Their results remain consultative_only and do not replace local checks or approval.\n\n"
        "Fixtures cover rendering and event translation, not a live native host session.\n"
    )
    files["bundle-manifest.json"] = _json({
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


def _conflict(path: Path, output: Path, expected: bytes) -> bool:
    current = path
    while True:
        if _redirected(current):
            return True
        if current != path and current.exists() and not current.is_dir():
            return True
        if current == output:
            break
        current = current.parent
    if path.exists():
        return not path.is_file() or path.read_bytes() != expected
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
    files = _render(workspace, target, report, runtime_dir, config_file)
    encoded = {name: value.encode("utf-8") for name, value in sorted(files.items())}
    conflicts = [name for name, content in encoded.items()
                 if _conflict(destination / name, destination, content)]
    result: dict[str, Any] = {
        "status": "conflict" if conflicts else "rendered", "target": target,
        "output": str(destination), "written": [], "unchanged": [],
        "conflicts": conflicts, "compatibility": report,
    }
    if conflicts:
        return result
    for name, content in encoded.items():
        path = destination / name
        if _conflict(path, destination, content):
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
