"""Pure decisions for explicit plan remapping and advisory integration risks."""

from __future__ import annotations

from aag.domain.errors import GovernanceError
from aag.domain.plans import check_size
from aag.domain.scope import validate_relative_target


def remap_tasks(plan: dict, mapping: dict) -> list[str]:
    """Replace only explicit governed links in the detached portable export."""
    check_size(mapping, 32_768)
    governed = {task["task_id"]: task for task in plan["tasks"] if "bounded_change" in task}
    if mapping.keys() - governed.keys():
        raise GovernanceError("invalid_plan_mapping", "Map only governed plan task IDs")
    for key, link in mapping.items():
        governed[key]["bounded_change"] = link
    return [key for key in governed if key not in mapping]


def _paths(paths: list[str], issues: list[str]) -> dict[str, str]:
    # Keep original spellings for display. Case-only collisions are a possible
    # integration risk when developers use filesystems with different semantics.
    result = {}
    for path in paths:
        try:
            validate_relative_target(path)
        except GovernanceError:
            issues.append("nonportable_path")
            continue
        if len(path) > 512:
            issues.append("nonportable_path")
            continue
        result.setdefault(path.casefold(), path)
    return result


def _target(item: dict) -> tuple[dict, dict]:
    issues = list(item["issues"])
    planned = _paths(item.get("scopes", []), issues)
    observed = _paths(item["observed"] or [], issues)
    paths = {}
    for key, path in planned.items():
        paths[key] = (path, "planned")
    for key, path in observed.items():
        paths[key] = (path, "both" if key in planned else "observed")
    base = item.get("base")
    current = item["current_base"]
    if item["ancestor"] and item["ancestor"] != base:
        issues.append("comparison_base_changed")
    dependencies = sorted(set(item.get("dependencies", [])))
    if len(dependencies) > 64:
        issues.append("dependencies_truncated")
    return {
        "work_id": item["work_id"], "project_ref": item["project_ref"],
        "worktree_ref": item["worktree_ref"], "base": base, "current_base": current,
        "ancestor": item["ancestor"], "base_changed": current != base if current and base else None,
        "dependencies": dependencies[:64],
        "planned_count": len(planned),
        "observed_count": None if item["observed"] is None else len(observed),
        "issues": sorted(set(issues)),
    }, paths


def integration_report(items: list[dict]) -> dict:
    targets, paths, risks = [], [], []
    remaining = 256
    for i, right in enumerate(items):
        target, files = _target(right)
        targets.append(target)
        paths.append(files)
        for j, left in enumerate(items[:i]):
            shared = sorted(set(left.get("resources", [])) & set(right.get("resources", [])))
            dependencies = sorted({a["project_ref"] for a, b in ((left, right), (right, left))
                                   if a["project_ref"] in b.get("dependencies", [])})
            overlap, diverged = [], False
            if left["repository_id"] and left["repository_id"] == right["repository_id"]:
                diverged = left["base"] != right["base"] or bool(
                    left["ancestor"] and right["ancestor"] and left["ancestor"] != right["ancestor"]
                )
                overlap = sorted(paths[j].keys() & files.keys())
            if not (shared or dependencies or overlap or diverged):
                continue
            examples = [
                {"path": files[key][0], "left": paths[j][key][1], "right": files[key][1]}
                for key in overlap[:min(32, remaining)]
            ]
            remaining -= len(examples)
            risks.append({
                "left": left["worktree_ref"], "right": right["worktree_ref"],
                "bases_differ": diverged, "shared_resources": shared[:64], "depends_on": dependencies,
                "overlap_count": len(overlap), "overlaps": examples,
                "truncated": len(examples) < len(overlap) or len(shared) > 64,
            })
    return {
        "schema_version": "1", "authority": "guidance_only", "targets": targets, "risks": risks,
        "checks": ["refresh_base", "revalidate_inputs_and_controls", "repeat_affected_checks",
                   "verify_dependencies_and_resources", "review_combined_changes"],
        "limitations": ["potential_conflicts_only", "no_semantic_guarantee", "declared_resources_only",
                        "ignored_files_excluded", "no_merge"],
    }
