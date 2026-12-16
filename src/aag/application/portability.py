"""Advisory worktree continuity. The caller selects and validates each destination."""

from __future__ import annotations

from collections.abc import Callable

from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.plans import check_identity, check_size, plan_reference
from aag.domain.portability import integration_report, remap_tasks


def transfer_plan(source, destination, plan_id: str, revision: int, *,
                  remap: dict | None = None) -> dict:
    """Transfer the immutable source only. Authorization and observations stay local."""
    check_identity(plan_id, revision)
    if revision is None:
        raise GovernanceError("invalid_plan_identity", "Select an exact source revision")
    original = source.store.evidence_scope()
    local = destination.store.evidence_scope()
    if original == local:
        raise GovernanceError("same_workspace", "Select a distinct implementation workspace")
    plan = source.plan_status(plan_id, export="json")
    if plan["plan_revision"] != revision:
        raise GovernanceError("plan_revision_conflict", "Review the current source revision")
    reference = {**plan_reference(plan), "project_binding": original}
    pending = remap_tasks(plan, {} if remap is None else remap)
    result = {"schema_version": "1", "source": reference, "pending": pending,
              "status": "remapping_required", "destination": None}
    if not pending:
        # Each physical store numbers its revisions starting at one. Never
        # silently replace a conflicting local revision or skip its history.
        try:
            existing = destination.plan_status(plan_id, export="json")
        except GovernanceError as exc:
            if exc.code != "plan_not_found":
                raise
            plan["plan_revision"] = 1
        else:
            current = existing["plan_revision"]
            if current > revision:
                raise GovernanceError("plan_revision_conflict", "Review the local plan history")
            if existing == dict(plan, plan_revision=current):
                plan["plan_revision"] = current
            else:
                # A same-number collision will be rejected atomically by the store.
                plan["plan_revision"] = min(current + 1, revision)
        receipt = destination.import_plan(plan)
        result.update(status="imported", destination={**receipt, "project_binding": local})
    return validate("plan_transfer", result)


def work_handoff(service, binding: dict, plan_id: str, *, revision: int | None = None,
                 task_id: str | None = None, document_refs: list[dict] | None = None,
                 previous: dict | None = None) -> dict:
    """Extend the legacy handoff without changing its schema or acquiring an edit."""
    response = {"schema_version": "1", "authority": "guidance_only", **binding}
    if previous is None:
        reference = service.plan_status(plan_id, revision, task_id, view="handoff",
                                        document_refs=document_refs)
        response.update(status="created", changes=[], handoff=reference)
    else:
        check_size(previous, 24_576)
        previous = validate("work_handoff", previous)
        if previous["work_id"] != binding["work_id"]:
            raise GovernanceError("handoff_work_mismatch", "Select the original work")
        if any(previous[key] != binding[key] for key in ("project_ref", "worktree_ref")):
            raise GovernanceError("handoff_project_mismatch", "Select the original project and worktree")
        check = service.plan_status(plan_id, revision, task_id, view="handoff",
                                    handoff=previous["handoff"], document_refs=document_refs)
        changes = [f"{key}_changed" for key in ("branch", "head") if previous[key] != binding[key]]
        changes.extend(check["changes"])
        response.update(status="changed" if changes else "current", changes=changes,
                        handoff=check["reference"])
    return validate("work_handoff", response)


def integration(targets: list[dict], *, validate_checkout: Callable, changed_files: Callable,
                base_commit: Callable, merge_base: Callable) -> dict:
    """Inspect only explicitly selected worktrees and retain per-target failures."""
    if len(targets) > 64:
        raise GovernanceError("integration_limit", "Select at most 64 worktrees")
    if len({target["worktree_ref"] for target in targets}) != len(targets):
        raise GovernanceError("duplicate_worktree", "Compare distinct worktrees")
    observations = []
    for target in targets:
        issues = []
        item = {**target, "repository_id": None, "observed": None,
                "ancestor": None, "current_base": None, "issues": issues}
        observations.append(item)
        if target.get("error"):
            issues.append(target["error"])
            continue
        try:
            checkout = validate_checkout(target["checkout"])
            item["repository_id"] = checkout["repository_id"]
            try:
                item["current_base"] = base_commit(checkout)
            except GovernanceError as exc:
                # Still compare against the recorded base when the local remote
                # tracking ref is gone. An absent ref is not an empty diff.
                issues.append(exc.code)
            item["ancestor"] = merge_base(checkout, item["current_base"] or target["base"])
            item["observed"] = changed_files(checkout, item["ancestor"])
        except (GovernanceError, OSError) as exc:
            issues.append(getattr(exc, "code", "git_unavailable"))
    return validate("integration_report", integration_report(observations))
