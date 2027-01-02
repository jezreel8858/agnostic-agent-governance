"""Pure rules for the single bounded-change task, not a general workflow engine."""

from __future__ import annotations

import hashlib

from aag.domain.errors import GovernanceError
from aag.domain.scope import validate_relative_target
from aag.domain.serialization import canonical_digest, json_copy

COMPLETION_KIND = "bounded_change_v1"
MAX_PROPOSAL_REVISION = (1 << 63) - 1


def task_identity(task_id: str, proposal_revision: int) -> None:
    if (type(task_id) is not str or not task_id.strip() or len(task_id) > 128
            or "\x00" in task_id or type(proposal_revision) is not int
            or not 1 <= proposal_revision <= MAX_PROPOSAL_REVISION):
        raise GovernanceError("invalid_task_identity", "Task ID and positive proposal revision required")


def declared_paths(payload: dict) -> tuple[str, ...]:
    """Validate explicit paths and include all changed files in every check's evidence."""
    task_identity(payload["task_id"], payload["proposal_revision"])
    changes = [validate_relative_target(item["path"]) for item in payload["changes"]]
    if len({path.casefold() for path in changes}) != len(changes):
        raise GovernanceError("duplicate_change_target", "Changes must address distinct portable paths")
    names = [item["name"] for item in payload["checks"]]
    if len(set(names)) != len(names):
        raise GovernanceError("duplicate_task_check", "Each named check may run only once per proposal")
    paths = set(changes)
    for check in payload["checks"]:
        paths.update(validate_relative_target(path) for path in check["inputs"])
    if len(paths) > 256:
        raise GovernanceError("task_scope_too_large", "At most 256 explicitly declared input files")
    if len({path.casefold() for path in paths}) != len(paths):
        raise GovernanceError("ambiguous_task_paths", "Input paths must have one portable spelling")
    return tuple(sorted(paths))


def expected_manifest(before: dict, changes: list[dict]) -> dict:
    after = {item["path"]: json_copy(item) for item in before["files"]}
    for change in changes:
        observed = after[change["path"]]
        if observed["sha256"] != change["before_sha256"]:
            raise GovernanceError("preimage_mismatch", change["path"])
        content = change["content"].encode("utf-8")
        after[change["path"]] = {
            "path": change["path"], "exists": True,
            "sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content),
        }
    return {"schema_version": "1", "files": [after[path] for path in sorted(after)]}


def verification_binding(task: dict) -> dict:
    """Identify the exact proposal and content a check or completion attests to."""
    return {
        "task_id": task["task_id"], "proposal_revision": task["proposal_revision"],
        "proposal_digest": task["proposal_digest"],
        "manifest_digest": canonical_digest(task["proposal"]["expected_manifest"]),
    }


def write_observed(run: dict) -> bool:
    verification = (run.get("result") or {}).get("verification") or {}
    return verification.get("kind") in {"content_sha256", "reconciled_content_sha256"}


def completion_reasons(task: dict, operations: list[dict], *, workspace_binding: str) -> list[str]:
    """Require observed effects and checks bound to this proposal and its exact inputs."""
    proposal = task["proposal"]
    expected = proposal["expected_manifest"]
    binding = verification_binding(task)
    reasons = []
    planned = proposal["operations"]
    if len(operations) != len(planned):
        return ["task_operation_count_mismatch"]
    for expected_op, entry in zip(planned, operations, strict=True):
        run = entry["run"]
        prefix = str(entry["position"])
        if (entry["position"] != expected_op["position"]
                or entry["role"] != expected_op["role"]
                or run["request_digest"] != expected_op["request_digest"]
                or canonical_digest(run["request"]) != expected_op["request_digest"]):
            reasons.append("operation_binding_mismatch:" + prefix)
            continue
        if run["status"] != "succeeded":
            reasons.append("operation_not_succeeded:" + prefix)
            continue
        if (run["project_digest"] != proposal["project_digest"]
                or run["policy_digest"] != proposal["policy_digest"]
                or canonical_digest(run["policy"]) != run["policy_digest"]):
            reasons.append("operation_context_mismatch:" + prefix)
        approval = task.get("approval") or {}
        authorization = run.get("authorization") or {}
        if (approval.get("proposal_digest") != task["proposal_digest"]
                or approval.get("task_id") != task["task_id"]
                or approval.get("proposal_revision") != task["proposal_revision"]
                or not approval.get("authorization_id")
                or authorization.get("authorization_id") != approval["authorization_id"]
                or authorization.get("request_digest") != run["request_digest"]):
            reasons.append("operation_approval_mismatch:" + prefix)
        result = run.get("result") or {}
        if result.get("outcome") != "succeeded":
            reasons.append("operation_outcome_mismatch:" + prefix)
        verification = result.get("verification") or {}
        if entry["role"] == "apply":
            if not write_observed(run):
                reasons.append("write_not_observed:" + prefix)
        else:
            evidence = result.get("evidence") or []
            command = next((item for item in evidence if item.get("kind") == "command_result"), {})
            if (verification.get("kind") != "named_check" or command.get("exit_code") != 0
                    or command.get("argv") != run["request"]["parameters"]["argv"]
                    or command.get("check") != run["request"]["parameters"]["check"]):
                reasons.append("check_not_observed:" + prefix)
            observation = verification.get("task_inputs") or {}
            if verification.get("kind") == "named_check":
                # Earlier clients never established a physical identity for their checks.
                observed = observation.get("workspace_binding")
                if not observed:
                    reasons.append("verification_scope_unknown")
                elif observed != workspace_binding:
                    reasons.append("verification_scope_changed")
            if (observation.get("binding") != binding
                    or observation.get("before") != expected
                    or observation.get("after") != expected):
                reasons.append("check_input_mismatch:" + prefix)
    return reasons


def check_inputs(task: dict, entries: list[dict], manifest: dict | None) -> dict[int, str]:
    """Compare only the declared check inputs at the current stage of the change."""
    proposal = task["proposal"]
    applied = entries and entries[0]["run"]["status"] == "succeeded"
    expected = proposal["expected_manifest" if applied else "input_manifest"]
    wanted = {item["path"]: item for item in expected["files"]}
    actual = {item["path"]: item for item in manifest["files"]} if manifest else {}

    def state(paths):
        if any(p not in wanted or p not in actual for p in paths):
            return "unknown"
        if any(wanted[p]["exists"] and not actual[p]["exists"] for p in paths):
            return "missing"
        if any(wanted[p] != actual[p] for p in paths):
            return "changed"
        return "planned" if any(not wanted[p]["exists"] for p in paths) else "verified"

    return {op["position"]: state(op["declared_inputs"]) for op in proposal["operations"]
            if op["role"] == "verify"}


def current_verification(task: dict, entries: list[dict], manifest: dict | None,
                         context_reasons: list[str], *, workspace_binding: str,
                         unresolved: bool) -> tuple[str, list[str]]:
    """Derive current status without changing the historical completion or any run."""
    reasons = completion_reasons(task, entries, workspace_binding=workspace_binding) + context_reasons
    proposal = task["proposal"]
    states = [entry["run"]["status"] for entry in entries]
    applied = states and states[0] == "succeeded"
    expected_now = proposal["expected_manifest"] if applied else proposal["input_manifest"]
    inputs_match = manifest is not None and manifest == expected_now
    if manifest is None:
        reasons.append("inputs_unavailable")
    elif not inputs_match:
        reasons.append("task_inputs_changed")
    if not task["is_current"]:
        reasons.append("task_superseded")
    if task["approval"] is None:
        reasons.append("task_not_approved")
    completion = task["completion"]
    if completion is None:
        reasons.append("completion_not_recorded")
    elif (not applied
          or any(completion[key] != value for key, value in verification_binding(task).items())
          or completion["run_ids"] != [entry["run"]["run_id"] for entry in entries]):
        reasons.append("completion_binding_mismatch")
    if unresolved:
        reasons.append("workspace_has_unresolved_effects")

    if not task["is_current"]:
        status = "superseded"
    elif "running" in states:
        status = "running"
    elif "needs_reconciliation" in states:
        status = "needs_reconciliation"
    elif "failed" in states:
        status = "failed"
    elif (context_reasons or not inputs_match
          or "verification_scope_unknown" in reasons or "verification_scope_changed" in reasons):
        status = "stale"
    elif task["approval"] is None:
        status = "pending_approval"
    elif not reasons:
        status = "completed"
    elif states and all(state == "ready" for state in states):
        status = "ready"
    else:
        status = "incomplete"
    return status, sorted(set(reasons))
