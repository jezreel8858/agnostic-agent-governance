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


def check_page(limit: int, query: str = "", after: str | None = None) -> None:
    if (type(limit) is not int or not 1 <= limit <= 50 or not isinstance(query, str)
            or len(query) > 128 or "\x00" in query):
        raise GovernanceError("invalid_page", "Use limit 1 to 50 and a query of up to 128 characters")
    if after is not None:
        check_identity(after, None)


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
    check_dependencies(dependencies)


def satisfied_tasks(dependencies: dict, reported: set) -> set:
    """Only current reports with all transitive prerequisites count for continuity."""
    resolved = set()
    while ready := {key for key in reported - resolved if resolved.issuperset(dependencies[key])}:
        resolved.update(ready)
    return resolved


def check_dependencies(dependencies: dict) -> None:
    keys = set(dependencies)
    if satisfied_tasks(dependencies, keys) != keys:
        raise GovernanceError("invalid_plan_dependencies", "Missing or cyclic task references")


def plan_reference(plan: dict) -> dict:
    return {"plan_id": plan["plan_id"], "plan_revision": plan["plan_revision"],
            "plan_digest": canonical_digest(plan)}


def latest(records: list[dict], kind: str) -> dict | None:
    return next((item for item in reversed(records) if item["kind"] == kind), None)


def implementation_binding(namespace: str, reference: dict, record: dict, manifest: dict, *,
                           review_scope=None) -> str:
    return canonical_digest({
        **reference, "namespace": namespace, "task_id": record["task_id"], "record_id": record["record_id"],
        "manifest_digest": canonical_digest(manifest),
        **({"review_scope": review_scope} if review_scope is not None else {}),
    })


def check_local_binding(namespace: str, reference: dict, implementation: dict) -> None:
    """Legacy and copied observations stay readable but cannot establish local evidence."""
    observed = implementation["observation"]
    expected = implementation_binding(namespace, reference, implementation, observed["manifest"],
                                      review_scope=observed.get("review_scope"))
    if observed["binding_digest"] != expected:
        raise GovernanceError("review_binding_mismatch",
                              "Register a new implementation in this workspace and runtime")


def matches_implementation(review: dict, implementation: dict) -> bool:
    return (review["implementation_id"] == implementation["record_id"]
            and review["binding_digest"] == implementation["observation"]["binding_digest"])


def pending_work(note: dict | None, implementation: dict | None) -> list[str]:
    return note.get("pending", []) if note and (
        not implementation or note["expected_version"] > implementation["expected_version"]
    ) else []


def review_provenance(review: dict, confirmations: dict, current: bool) -> dict:
    """Only a local operator can corroborate an external receipt, never the reporting agent."""
    origin = review["origin"]
    # The binding already commits to the physical namespace, revision, task and observed manifest.
    fact = {k: v for k, v in review.items() if k != "observation"}
    digest = canonical_digest({"schema_version": "1", "review": fact})
    receipt = confirmations.get(digest) if origin in {"other_session", "native_subagent", "external"} else None
    return {
        "schema_version": "1", "origin": origin, "review_digest": digest,
        "provenance": "operator_confirmed" if receipt else "self_review" if origin == "self_review" else "declared",
        "independence": "operator_confirmed" if receipt else "unverified",
        "current": current, "verdict": review["verdict"], "receipt": receipt,
        "implementation_id": review["implementation_id"], "binding_digest": review["binding_digest"],
    }


def pending_references(latest_by_kind: dict[str, dict], *, independent=False, confirmations=None) -> list[str]:
    """Independent historical pointers, without asserting the implementation is current."""
    implementation = latest_by_kind.get("implementation")
    note = latest_by_kind.get("progress")
    review = latest_by_kind.get("review")
    records = []
    if note and pending_work(note, implementation):
        records.append(note)
    if review and implementation and matches_implementation(review, implementation):
        if (review["verdict"] != "PASS" or independent and not
                review_provenance(review, confirmations or {}, False)["receipt"]):
            records.append(review)
    elif independent and implementation:
        records.append(implementation)
    return [r["record_id"] for r in sorted(records, key=lambda r: r["expected_version"])]


def progress(task: dict, records: list[dict], *, current: bool, verified: dict, confirmations=None) -> dict:
    """A later implementation supersedes prior reviews, including for identical bytes."""
    implementation = latest(records, "implementation")
    review = latest(records, "review")
    note = latest(records, "progress")
    pending = pending_work(note, implementation)
    reviewed = bool(review and implementation and matches_implementation(review, implementation))
    independent = "review_requirement" in task
    needs_review = independent or task.get("review_required", False) or bool(review)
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
    elif independent and not review_provenance(review, confirmations or {}, current)["receipt"]:
        state = "review_pending"
    else:
        state = "reported"
    result = {
        "task_id": task["task_id"], "state": state, "review_required": independent or task.get("review_required", False),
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


def dependency_state(tasks: list[dict], summaries: list[dict]) -> tuple[dict, set]:
    dependencies = {task["task_id"]: task.get("depends_on", []) for task in tasks}
    reported = {s["task_id"] for s in summaries if s["state"] == "reported"}
    complete = satisfied_tasks(dependencies, reported)
    return dependencies, complete


def next_task(tasks: list[dict], summaries: list[dict]) -> str | None:
    """Identify the first pending unit whose prerequisites have current evidence."""
    dependencies, complete = dependency_state(tasks, summaries)
    for task in tasks:
        if task["task_id"] not in complete and complete.issuperset(task.get("depends_on", [])):
            return task["task_id"]
    return None


def resume_state(status: dict) -> str:
    """Explain the existing selection, without electing a different task."""
    if not status["is_current"]:
        return "superseded"
    tasks = status["tasks"]
    if not tasks or any(t.get("unavailable", "").endswith(("_mismatch", "_conflict")) for t in tasks):
        return "inconsistent"
    if status["next_task_id"] is None:
        if all(t["state"] == "reported" for t in tasks):
            return "reported"
        return "blocked" if any("unavailable" in t for t in tasks) else "no_eligible_task"
    selected = next(t for t in tasks if t["task_id"] == status["next_task_id"])
    if ("unavailable" in selected or selected.get("bounded_status") in {
            "pending_approval", "running", "needs_reconciliation", "failed", "superseded", "stale"}):
        return "blocked"
    return "pending"
