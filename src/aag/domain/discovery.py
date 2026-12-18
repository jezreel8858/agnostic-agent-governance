"""Stable, non-authoritative names and exact batch selection for IDE inventories."""

from __future__ import annotations

import re

from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest

_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")


def project_aliases(known: dict[str, str], requests: dict[str, tuple[str, str | None]]) -> dict[str, str]:
    """Explicit names must be unique. Generate deterministic suffixes only for implicit names."""
    taken: dict[str, str] = {}
    aliases: dict[str, str] = {}

    def claim(path: str, name: str) -> None:
        if (not _NAME.fullmatch(name) or aliases.get(path, name) != name
                or taken.get(name.casefold(), path) != path):
            raise GovernanceError("workspace_alias_conflict", "Use unique portable aliases without remapping")
        taken[name.casefold()] = path
        aliases[path] = name

    for name, path in known.items():
        claim(path, name)
    for path, (_, explicit) in requests.items():
        if explicit is not None:
            claim(path, explicit)
    for path in sorted(requests):
        if path in aliases:
            continue
        name = re.sub(r"[^A-Za-z0-9_-]", "-", requests[path][0])[:64]
        if not _NAME.fullmatch(name):
            name = ("project-" + name)[:64]
        if name.casefold() in taken:
            name = name[:51] + "-" + canonical_digest({"path": path})[:12]
        claim(path, name)
    return aliases


def selection_digest(workspace_id: str, anchor: str, source: str, rows: list[dict],
                     context: dict | None, *, inventory: str | None, issues: list[str]) -> str:
    """Bind the reviewed composition and coverage, independently of ordering or Git progress."""
    fields = ("status", "reason", "path", "alias", "modules", "workspace_id",
              "repository_id", "project_id", "manifest_digest")
    composition = [{key: item[key] for key in fields if key in item} for item in rows]
    return canonical_digest({"workspace_id": workspace_id, "anchor": anchor, "source": source,
                             "inventory": inventory, "issues": sorted(set(issues)), "context": context,
                             "composition": sorted(composition, key=canonical_digest)})


def discrepancy(reason: str, alias: str | None = None) -> dict:
    if reason in {"outside_discovery_policy", "project_not_in_window"}:
        status = "outside_policy"
    elif reason in {"workspace_alias_conflict", "overlapping_projects", "duplicate_workspace",
                    "nested_git_checkout"}:
        status = "ambiguous"
    elif reason in {"project_redirected", "project_binding_changed", "database_changed",
                    "checkout_changed", "project_remapped", "workspace_identity_mismatch"}:
        status = "identity_changed"
    elif reason in {"discovery_path_missing", "discovery_path_unavailable", "workspace_unavailable"}:
        status = "unavailable"
    else:
        status = "pending"
    return {"status": status, "reason": reason, **({"alias": alias} if alias else {})}


def reconcile(*, source: str, available: bool, cached: bool, issues: list[str], inventory: dict,
              baseline: dict, observed: dict, changes: list[dict], modules: bool, target: dict | None) -> dict:
    """Compare evidence with verified aliases. Absence never revokes a binding."""
    changes = changes + [discrepancy(item["reason"], item["alias"]) for item in inventory["suspended"]]
    if not available or source == "registry":
        coverage = "unknown"
    elif source == "roots" and set(issues) == {"roots_coverage_unknown"}:
        coverage = "unknown"
    elif issues or source == "jetbrains" or any("reason" in row for row in changes):
        coverage = "partial"
    else:
        coverage = "complete"
    for project in inventory["projects"]:
        alias = project["alias"]
        if alias not in observed:
            if available and source != "registry":
                changes.append({"alias": alias, "status": "not_observed"})
            continue
        previous = set(baseline.get(project["project_ref"], ()))
        present = set(observed[alias])
        if present - previous:
            changes.append({"alias": alias, "status": "module_added", "count": len(present - previous)})
        if coverage == "complete" and previous - present:
            changes.append({"alias": alias, "status": "module_removed", "count": len(previous - present)})
    changes.sort(key=lambda item: (item.get("alias", ""), item["status"], item.get("reason", "")))
    attention = any(item["status"] not in {"module_added", "module_removed", "worktree"}
                    and (item["status"] != "not_observed" or coverage == "complete") for item in changes)
    result = {"schema_version": "1", "source": source, "available": available, "coverage": coverage,
              "cached": cached, "changed": bool(changes), "issues": sorted(set(issues)),
              "changes": changes, "operator_required": attention or not available}
    if modules:
        result["modules"] = observed
    if target is not None:
        result["target"] = target
        if target["status"] not in {"resolved", "worktree"}:
            result["operator_required"] = True
    return result
