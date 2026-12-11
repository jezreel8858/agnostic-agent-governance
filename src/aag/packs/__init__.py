"""Explicit access to bundled declarative packs; no plugin discovery or downloads."""

from __future__ import annotations

import json
from importlib.resources import files
from typing import Any

from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.models import Policy
from aag.domain.scope import validate_relative_target

_BUNDLED_PACKS = frozenset({"software-engineering"})


def read_pack_file(relative_path: str, name: str = "software-engineering") -> str:
    """Read one exact bundled resource, never a filesystem or network search."""
    if type(name) is not str or name not in _BUNDLED_PACKS:
        raise GovernanceError("unknown_pack", "The requested pack is not bundled.")
    validate_relative_target(relative_path)
    try:
        return files("aag.packs").joinpath(name, *relative_path.split("/")).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        raise GovernanceError("pack_resource_unavailable", "The requested pack resource is unavailable.") from exc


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
    return manifest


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


__all__ = ["load_default_policy", "load_manifest", "load_policy", "load_workflow", "read_pack_file"]
