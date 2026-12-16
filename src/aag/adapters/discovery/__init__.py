"""Translate bounded folder inventories into proposed or verified physical project bindings."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path

from aag.adapters.evidence.filesystem import read_bounded
from aag.adapters.storage.paths import directory_id, portable_path
from aag.adapters.worktrees import inspect_checkout
from aag.domain.discovery import project_aliases, selection_digest
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest

from .descriptor import direct, read_workspace, setup
from .sources import MAX_FOLDERS, collect, local_path

__all__ = ["checkout_identity", "collect", "discover", "group", "local_path", "observed_checkout",
           "read_workspace", "setup", "source_digest", "target_root"]


def source_digest(path: Path) -> str:
    direct(path)
    return sha256(read_bounded(path)).hexdigest()


def target_root(value: str, roots: set[Path]) -> Path:
    """Prove a supplied file or directory belongs to exactly one allowed checkout."""
    path = local_path(value)
    if ".." in Path(value).parts or len(path.parts) > MAX_FOLDERS:
        raise GovernanceError("invalid_project_path", "Use a direct local target")
    matches = [root for root in roots if path.is_relative_to(root)]
    if not matches:
        raise GovernanceError("outside_discovery_policy", "Select a file within the current window")
    if len(matches) != 1:
        raise GovernanceError("overlapping_projects", "Select one checkout")
    root, = matches
    direct(path)
    folder = path if path.is_dir() else path.parent
    if path.resolve(strict=True) != path or _root(folder, (root,), {root}) != root:
        raise GovernanceError("nested_git_checkout", "Use the exact checkout")
    return root


def _root(folder: Path, permitted: tuple[Path, ...], known: set[Path]) -> Path:
    """Only inspect ancestors within the explicit read policy. Never scan children."""
    if not folder.is_dir():
        raise GovernanceError("discovery_path_unavailable", "Expected a project directory")
    for path in (folder, *folder.parents):
        if not any(path.is_relative_to(p) for p in permitted):
            break
        if path in known or direct(path / ".git", missing_ok=True):
            return path
    raise GovernanceError("unverified_workspace", "No permitted repository root or existing registration")


def observed_checkout(root: Path, permitted: tuple[Path, ...], known: set[Path]) -> dict:
    def guard(path: Path) -> None:
        if not any(path.is_relative_to(p) for p in permitted):
            raise GovernanceError("outside_discovery_policy", "Git metadata outside the read policy")
        direct(path)

    try:
        info = inspect_checkout(root, include_dirty=False, guard=guard)
    except GovernanceError as exc:
        if exc.code != "not_git_checkout" or root not in known:
            raise
        identity = directory_id(root.stat())
        if not identity:
            raise GovernanceError("workspace_identity_unavailable", "No directory identity") from exc
        return {"workspace_id": canonical_digest({"directory": identity}),
                "repository_id": None, "linked": False, "branch": None, "head": None}
    if Path(info["root"]) != root:
        raise GovernanceError("overlapping_projects", "Choose the repository root, not an internal module")
    return {k: info[k] for k in ("workspace_id", "repository_id", "linked", "branch", "head")}


def checkout_identity(root: Path, allowed: list[Path]) -> tuple[str, str | None]:
    """Recheck the Git origin and checkout without enumerating other projects."""
    direct(root)
    info = observed_checkout(root, (root, *allowed), {root})
    return info["workspace_id"], info["repository_id"]


def _check_disjoint(roots: set[Path]) -> None:
    seen = set()
    for root in roots:
        key = portable_path(root)
        if any(key.is_relative_to(p) or p.is_relative_to(key) for p in seen):
            raise GovernanceError("overlapping_projects", "Select disjoint roots without submodules or nested repositories")
        seen.add(key)


def _diagnose(row: dict, exc: Exception) -> None:
    code = "discovery_access_denied" if isinstance(exc, OSError) else "invalid_project_config"
    if isinstance(exc, GovernanceError):
        code = exc.code
    row.update(status="pending", reason=code)


def group(anchor, entries, admitted, allowed, issues, *, deadline=None):
    """Group only requested folders. Share the read boundary with local admission."""
    if len(entries) > MAX_FOLDERS:
        raise GovernanceError("discovery_limit", "At most 128 folders")
    if deadline is None:
        deadline = time.monotonic() + 30
    known = {anchor, *admitted.values()}
    permitted = (*known, *allowed)

    def guard(path: Path) -> None:
        if time.monotonic() > deadline:
            raise GovernanceError("discovery_timeout", "Workspace discovery exceeded its time budget")
        if not path.is_absolute() or not any(path.is_relative_to(parent) for parent in permitted):
            raise GovernanceError("outside_discovery_policy", "Ask the operator to allow inspection")

    rows: list[dict] = []
    roots: dict[Path, set[str]] = {}
    requests: dict[str, tuple[str, str | None]] = {}
    for entry in entries:
        folder = entry["path"]
        try:
            guard(folder)
            direct(folder)
            # Windows file: URIs can vary the drive and folder case between clients.
            # Keep the canonical spelling used to derive aliases and SQLite paths.
            canonical = folder.resolve(strict=True)
            if canonical != folder:
                raise GovernanceError("discovery_link_rejected", "Use canonical folder paths")
            root = _root(canonical, permitted, known)
        except (GovernanceError, OSError) as exc:
            row = {"path": str(folder)}
            _diagnose(row, exc)
            rows.append(row)
            continue
        modules = roots.setdefault(root, set())
        if root != canonical:
            modules.add(canonical.relative_to(root).as_posix())
        previous = requests.get(str(root), (root.name, None))[1]
        alias = entry.get("alias")
        if alias and previous and alias != previous:
            raise GovernanceError("workspace_alias_conflict", "Multiple aliases for one checkout")
        requests[str(root)] = (root.name, alias or previous)

    if anchor not in roots:
        issues.append("anchor_not_reported")
    if len(roots) > 64:
        raise GovernanceError("discovery_limit", "At most 64 projects")
    _check_disjoint(known | set(roots))
    aliases = project_aliases({k: str(v) for k, v in admitted.items()}, requests)
    return rows, roots, aliases


def discover(
    anchor: Path, *, descriptor: Path | None = None, source: str = "registry",
    inventory: Path | None = None, folders: list[Path] | None = None, jetbrains: dict | None = None,
    admitted: dict[str, Path], allowed: list[Path], admit: str | None = None,
    dry_run: bool = False, initialize: Callable, load_project: Callable,
    check_root: Callable[[Path], None] | None = None, context: dict | None = None,
    returning: Callable[[Path, dict], bool] | None = None,
    preview_workspace=None, preview_inventory=None, expected_batch=None, confirm=None, active_paths=(),
) -> dict:
    """Detect, preview, and optionally materialize. Only ready rows can enter the index."""
    anchor = Path(os.path.abspath(anchor))
    workspace = (preview_workspace if dry_run and preview_workspace else
                 read_workspace(anchor, descriptor=descriptor))
    entries, issues = collect(anchor, source, admitted, inventory, folders, jetbrains,
                              preview_inventory if dry_run else None)
    deadline = time.monotonic() + 30
    rows, roots, aliases = group(anchor, entries, admitted, allowed, issues, deadline=deadline)
    if source == "jetbrains" and any(path not in roots for path in active_paths):
        issues.append("anchor_coverage_partial")
    known = {anchor, *admitted.values()}
    permitted = (*known, *allowed)

    def verify(root: Path) -> None:
        if time.monotonic() > deadline:
            raise GovernanceError("discovery_timeout", "Workspace discovery exceeded its time budget")
        direct(root)
        if check_root:
            check_root(root)

    seen = set()
    for root, modules in sorted(roots.items()):
        alias = aliases[str(root)]
        row = {"path": str(root), "alias": alias, "modules": sorted(modules),
               "new": root not in known, "diff": ""}
        rows.append(row)
        try:
            verify(root)
            row.update(observed_checkout(root, permitted, known))
            if row["workspace_id"] in seen:
                raise GovernanceError("duplicate_workspace", "Repeated checkout identity")
            seen.add(row["workspace_id"])
            if direct(root / ".aag" / "project.yaml", missing_ok=True):
                project, digest = load_project(root)
                row.update(project_id=project["project_id"], manifest_digest=digest)
            else:
                row.update(project_id=alias, manifest_digest=None,
                           diff=f"+ .aag/project.yaml (project_id={alias}, checks={{}})")
            if row["new"]:
                row.update(status="needs_admission", diff=f"+ {alias} -> {root}\n" + row["diff"])
            elif returning and returning(root, row):
                row.update(status="previously_admitted")
            else:
                row.update(status="ready" if row["manifest_digest"] else "would_initialize")
        except (ValueError, OSError, RecursionError) as exc:
            _diagnose(row, exc)

    selection = selection_digest(workspace["workspace_id"], str(anchor), source, rows, context,
                                 inventory=os.path.abspath(inventory) if inventory else None, issues=issues)
    digest = selection if any(row["status"] == "needs_admission" for row in rows) else None
    if (admit is not None and admit != digest
            or confirm is not None and (digest is not None or confirm != selection)):
        raise GovernanceError("workspace_admission_changed", "Review a fresh workspace sync --dry-run")
    if expected_batch is not None and expected_batch != (rows, sorted(set(issues))):
        raise GovernanceError("workspace_admission_changed", "Review a fresh onboarding plan")
    if not dry_run:
        for row in rows:
            if row["status"] == "previously_admitted" and (confirm or admit):
                row.update(status="ready")
            if row["status"] == "would_initialize" or row["status"] == "needs_admission" and admit:
                root = Path(row["path"])
                try:
                    verify(root)
                    actual = observed_checkout(root, permitted, known)
                    if (actual["workspace_id"] != row["workspace_id"]
                            or actual["repository_id"] != row["repository_id"]):
                        raise GovernanceError("workspace_identity_mismatch", "Checkout replaced")
                    if row["manifest_digest"] is None:
                        result = initialize(root, row["alias"])
                        if result["status"] != "created":
                            raise GovernanceError("manifest_changed", "Review the new manifest")
                        row.update(manifest_digest=result["digest"], initialized=True)
                    else:
                        _, current = load_project(root)
                        if current != row["manifest_digest"]:
                            raise GovernanceError("manifest_changed", "Review the changed manifest")
                    row.update(status="ready")
                except (ValueError, OSError, RecursionError) as exc:
                    _diagnose(row, exc)
    return {"workspace_id": workspace["workspace_id"], "source": source,
            "complete": not issues and all(item["status"] == "ready" for item in rows),
            "issues": sorted(set(issues)), "projects": rows, "admission_digest": digest,
            "selection_digest": selection if dry_run and not digest else None, "dry_run": dry_run}
