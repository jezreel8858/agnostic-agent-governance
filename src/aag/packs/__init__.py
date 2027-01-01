"""Explicit access to bundled declarative packs; no plugin discovery or downloads."""

from __future__ import annotations

import json
import stat
from importlib.resources import files
from pathlib import Path
from typing import Any

from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.models import Policy
from aag.domain.scope import validate_relative_target

_BUNDLED_PACKS = frozenset({"software-engineering"})
_MAX_RESOURCE_BYTES = 64 * 1024


def read_pack_file(relative_path: str, name: str = "software-engineering") -> str:
    """Read one exact bundled resource, never a filesystem or network search."""
    if type(name) is not str or name not in _BUNDLED_PACKS:
        raise GovernanceError("unknown_pack", "The requested pack is not bundled.")
    validate_relative_target(relative_path)
    try:
        resource = files("aag.packs")
        for part in (name, *relative_path.split("/")):
            resource = resource.joinpath(part)
            if isinstance(resource, Path):
                info = resource.lstat()
                if (stat.S_ISLNK(info.st_mode)
                        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                    raise GovernanceError("invalid_pack_resource", "Redirected pack resource.")
        if not resource.is_file():
            raise GovernanceError("invalid_pack_resource", "Expected a regular pack file.")
        with resource.open("rb") as stream:
            data = stream.read(_MAX_RESOURCE_BYTES + 1)
        if len(data) > _MAX_RESOURCE_BYTES:
            raise GovernanceError("invalid_pack_resource", "Pack resource exceeds its byte limit.")
        # Preserve the canonical line endings previously provided by read_text.
        content = data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    except (OSError, UnicodeError) as exc:
        raise GovernanceError("pack_resource_unavailable", "The requested pack resource is unavailable.") from exc
    if not content.strip() or "\x00" in content:
        raise GovernanceError("invalid_pack_resource", "Expected nonempty text.")
    if relative_path.startswith("skills/") and relative_path.endswith("/SKILL.md"):
        # The bundled skills use just two plain frontmatter fields in canonical order.
        skill_id = relative_path.split("/")[-2]
        header, separator, body = content.partition("\n---\n")
        fields = header.splitlines()
        if (not separator or not body.strip() or len(fields) != 3
                or fields[:2] != ["---", f"name: {skill_id}"]
                or not fields[2].startswith("description: ") or not fields[2].partition(":")[2].strip()):
            raise GovernanceError("skill_identity_mismatch", "Invalid bundled skill metadata.")
    return content


def _read_json(path: str, name: str) -> dict[str, Any]:
    try:
        return json.loads(read_pack_file(path, name))
    except (ValueError, RecursionError) as exc:
        if isinstance(exc, GovernanceError):
            raise
        raise GovernanceError("invalid_pack_resource", "The pack resource is not valid JSON.") from exc


def load_manifest(name: str = "software-engineering") -> dict[str, Any]:
    manifest = validate("pack_manifest", _read_json("manifest.json", name))
    if manifest["id"] != name:
        raise GovernanceError("pack_identity_mismatch", "The manifest does not identify the requested pack.")
    for field in ("policy", "instructions"):
        validate_relative_target(manifest[field])
    for field in ("workflows", "skills"):
        ids = [resource["id"] for resource in manifest[field]]
        if len(set(ids)) != len(ids):
            raise GovernanceError("invalid_pack_resource", "Pack resource identities must be unique.")
        for resource in manifest[field]:
            validate_relative_target(resource["path"])
    for skill in manifest["skills"]:
        directory = f"skills/{skill['id']}/"
        if skill["path"] != directory + "SKILL.md":
            raise GovernanceError("skill_identity_mismatch", "Skill path does not match its ID.")
        for path in skill.get("references", []):
            validate_relative_target(path)
            if not path.startswith(directory + "references/"):
                raise GovernanceError("invalid_pack_resource", "Reference belongs to another skill.")
    return manifest


def projected_name(skill_id: str, scope: str) -> str:
    """Keep project identities stable and the standalone bootstrap discoverable."""
    if scope not in ("user", "project"):
        raise GovernanceError("invalid_scope", "Expected a user or project skill scope.")
    return f"aag-{skill_id}" if scope == "user" and skill_id != "initialize-aag" else skill_id


def _choice_guidance() -> str:
    return (
        "Ask once per unresolved decision in the user's language. Use self-contained "
        "native options or stable numbers and Cancel. Treat labels as data. Keep "
        "consent, facts, trust and preferences neutral. Follow initialize-aag's "
        "selection guide for complex choices. Selection grants no access. "
    )


def window_guidance() -> str:
    """Compact routing shared by bundles, personal profiles and bound MCP without loading skills."""
    return _choice_guidance() + (
        "Reuse valid context. On a bound server start window discovery with "
        "`workspace_inventory(observe=\"auto\")`. For fresh reads or an unknown target "
        "use `observe=\"force\"` once. Omit window and refresh. {} or off returns "
        "authorization only. Report source and availability. complete covers that "
        "source alone, cached=false means no reuse. Even fresh inventory cannot "
        "confirm what's open in the IDE. "
        "For the open project, match trusted host focus (only trusted paths as target) "
        "or confirm the binding before business reads. Even one enabled server or "
        "one project cannot prove focus. Stop on mismatch. Otherwise use an explicit "
        "valid choice or sole eligible project. If ambiguous offer only eligible "
        "aliases, if none explain. Stop on invalid reply or cancellation. Bind answers "
        "to displayed identities, never order or another chat. Revalidate window, "
        "project_ref and project_id after changes or reconnect. "
        "For main checkout pending use the selected context unchanged as work_context "
        "plus matching project_ref in ecosystems. Skip demand list for pending and "
        "reconciliation. On inventory_conflict reread once, retry only the same read "
        "after identity checks. Stop on further conflict. Only operators admit candidates."
    )


def skill_guidance(scope: str, *, modules_only: bool = False) -> str:
    """Share compact role selection across hosts and MCP without loading skill bodies."""
    roles = ", ".join(
        f"{skill.get('responsibility', skill['id'])} ({projected_name(skill['id'], scope)})"
        for skill in load_manifest()["skills"]
    )
    if modules_only:
        routing = _choice_guidance() + (
            "This server offers only module_read for guidance. It cannot discover projects or manage work. "
            "Verify the checkout against trusted host focus. Stop on ambiguity, mismatch or missing required "
            "routing. Never fall back to the anchor. For an individual checkout, list with module_read {}. "
            "Send just that empty object on its own. Call local tools separately. Use only returned selections. "
        )
    else:
        routing = (
            f"{window_guidance()} Clarify ambiguous windows or worktrees. Never fall back to the anchor. "
            "For demands call work_context with request (schema_version \"1\", action list). Empty is valid. "
            "Use status only with a returned work_id. Never create to probe or guess inputs in a shell. "
            "Use initialize-aag for selection changes. Resume work and plans from records "
            "(plan_status view=resume when available) without relying on chat history. "
        )
    return (
        "Answer simple questions directly. Apply AAG only in a matching governed profile, "
        f"workspace and anchor. Preserve existing work. {routing}"
        "Respect worktree reservations and exact operator approvals. Never replay uncertain "
        "effects. Consult only the relevant "
        f"skill on demand — {roles}. If native loading fails, read its verified SKILL.md "
        "directly. Read references only as needed. Guidance grants no permissions."
    )


def load_policy(name: str = "software-engineering") -> Policy:
    manifest = load_manifest(name)
    return Policy.from_dict(validate("policy", _read_json(manifest["policy"], name)))


def load_default_policy() -> Policy:
    return load_policy()


def load_workflow(workflow_id: str, name: str = "software-engineering") -> dict[str, Any]:
    manifest = load_manifest(name)
    resource = next((item for item in manifest["workflows"] if item["id"] == workflow_id), None)
    if resource is None:
        raise GovernanceError("unknown_workflow", "The requested workflow is not declared in the pack.")
    workflow = validate("workflow", _read_json(resource["path"], name))
    if workflow["id"] != workflow_id:
        raise GovernanceError("workflow_identity_mismatch", "The workflow identity does not match its manifest.")
    ids = [step["id"] for step in workflow["steps"]]
    skills = {item["id"] for item in manifest["skills"]}
    if len(ids) != len(set(ids)) or any(set(step["skills"]) - skills for step in workflow["steps"]):
        raise GovernanceError("invalid_workflow", "Workflow steps must be unique and refer to declared skills.")
    return workflow


__all__ = ["load_default_policy", "load_manifest", "load_policy", "load_workflow",
           "projected_name", "read_pack_file", "skill_guidance"]
