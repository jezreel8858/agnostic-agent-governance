"""Portable plans and derived collaboration progress. No execution or authorization."""

from __future__ import annotations

import re

from aag.domain.errors import GovernanceError
from aag.domain.scope import validate_relative_target
from aag.domain.serialization import canonical_digest, canonical_json
from aag.domain.tasks import task_identity


def check_size(value: dict, limit: int) -> None:
    if len(canonical_json(value).encode("utf-8")) > limit:
        raise GovernanceError("request_too_large", f"Maximum canonical JSON size is {limit} bytes")


def check_identity(plan_id: str, revision: int | None, *selectors: str | None) -> None:
    if (not isinstance(plan_id, str)
            or any(value is not None and (not isinstance(value, str)
                   or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", value))
                   for value in (plan_id, *selectors))
            or revision is not None and (type(revision) is not int or not 1 <= revision <= 2147483647)):
        raise GovernanceError("invalid_plan_identity", "Invalid plan, revision or selector")


def check_plan(plan: dict) -> None:
    check_identity(plan["plan_id"], plan["plan_revision"])
    paths = {validate_relative_target(path) for path in plan["scope"]}
    if len({path.casefold() for path in paths}) != len(paths):
        raise GovernanceError("ambiguous_plan_scope", "Use one portable spelling for each file")
    dependencies = {}
    entries = 0
    for task in plan["tasks"]:
        key = task["task_id"]
        if key in dependencies:
            raise GovernanceError("duplicate_plan_task", key)
        if not paths.issuperset(task["scope"]):
            raise GovernanceError("plan_scope_mismatch", key)
        entries += len(task["scope"])
        if entries > 256:
            raise GovernanceError("plan_scope_too_large", "At most 256 task file entries")
        if link := task.get("bounded_change"):
            task_identity(link["task_id"], link["proposal_revision"])
        dependencies[key] = task.get("depends_on", [])
    # Check references only. Tasks need not be listed in dependency order.
    resolved = set()
    while dependencies:
        ready = {key for key, refs in dependencies.items() if resolved.issuperset(refs)}
        if not ready:
            raise GovernanceError("invalid_plan_dependencies", "Missing or cyclic task references")
        for key in ready:
            del dependencies[key]
        resolved.update(ready)


def plan_reference(plan: dict) -> dict:
    return {"plan_id": plan["plan_id"], "plan_revision": plan["plan_revision"],
            "plan_digest": canonical_digest(plan)}


def latest(records: list[dict], kind: str) -> dict | None:
    return next((item for item in reversed(records) if item["kind"] == kind), None)


def implementation_binding(namespace: str, reference: dict, record: dict, manifest: dict) -> str:
    return canonical_digest({
        **reference, "namespace": namespace, "task_id": record["task_id"], "record_id": record["record_id"],
        "manifest_digest": canonical_digest(manifest),
    })


def check_local_binding(namespace: str, reference: dict, implementation: dict) -> None:
    """Legacy and copied observations stay readable but cannot establish local evidence."""
    observed = implementation["observation"]
    expected = implementation_binding(namespace, reference, implementation, observed["manifest"])
    if observed["binding_digest"] != expected:
        raise GovernanceError("review_binding_mismatch",
                              "Register a new implementation in this workspace and runtime")


def matches_implementation(review: dict, implementation: dict) -> bool:
    return (review["implementation_id"] == implementation["record_id"]
            and review["binding_digest"] == implementation["observation"]["binding_digest"])


def progress(task: dict, records: list[dict], *, current: bool, verified: dict) -> dict:
    """A later implementation supersedes prior reviews, including for identical bytes."""
    implementation = latest(records, "implementation")
    review = latest(records, "review")
    note = latest(records, "progress")
    pending = note.get("pending", []) if note and (
        not implementation or note["expected_version"] > implementation["expected_version"]
    ) else []
    reviewed = bool(review and implementation and matches_implementation(review, implementation))
    needs_review = task.get("review_required", False) or bool(review)
    if pending:
        state = "pending"
    elif not implementation:
        state = "implementation_pending"
    elif not current:
        state = "stale"
    elif needs_review and not reviewed:
        state = "review_pending"
    elif reviewed and review["verdict"] != "PASS":
        state = "changes_requested" if review["verdict"] == "CHANGES_REQUESTED" else "inconclusive"
    else:
        state = "reported"
    result = {
        "task_id": task["task_id"], "state": state, "review_required": task.get("review_required", False),
        "mode": "governed" if "bounded_change" in task else "guided",
        "last_record_id": records[-1]["record_id"] if records else None,
        "implementation_current": current,
        **verified,
    }
    if note:
        result["progress_id"] = note["record_id"]
    if implementation:
        result.update(implementation_id=implementation["record_id"],
                      binding_digest=implementation["observation"]["binding_digest"])
    if review:
        result["review"] = {
            "record_id": review["record_id"], "verdict": review["verdict"],
            "favorable": review["verdict"] == "PASS", "current": current and reviewed,
            "origin": review["origin"], "independence": "unverified",
        }
    return result


def next_task(tasks: list[dict], summaries: list[dict]) -> str | None:
    """Identify the first pending unit whose prerequisites have current evidence."""
    complete = set()
    changed = True
    while changed:
        changed = False
        for task, summary in zip(tasks, summaries, strict=True):
            if (summary["state"] == "reported" and task["task_id"] not in complete
                    and complete.issuperset(task.get("depends_on", []))):
                complete.add(task["task_id"])
                changed = True
    for task in tasks:
        if task["task_id"] not in complete and complete.issuperset(task.get("depends_on", [])):
            return task["task_id"]
    return None
