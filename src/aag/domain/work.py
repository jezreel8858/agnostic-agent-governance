"""Decisions over immutable work references. A reservation is never approval."""

from aag.domain.errors import GovernanceError
from aag.domain.plans import plan_reference

RECOVERY_METHODS = frozenset({"resolve", "reconcile", "reconcile_task", "recover_work_item_read"})


def require(condition: object, code: str, hint: str) -> None:
    if not condition:
        raise GovernanceError(code, hint)


def participation(work: dict, role: str | None) -> None:
    require(work["status"] == "active", "work_inactive", "Select an active work item")
    require(role == "implementation", "writer_required", "Select an implementation session")


def transition(current: str, action: str, occupied: bool) -> str:
    desired = {"resume": "active", "pause": "paused", "close": "closed"}[action]
    if current != desired:
        require(current != "closed", "work_closed", "Closed history is read-only")
        require(not occupied, "work_reserved", "Release each checkout before pausing or closing")
    return desired


def check_writer(lease: dict, session_ref: str, generation: int | None,
                 now: int, *, recovery: bool = False) -> None:
    require(lease["holder"] == session_ref and lease["generation"] == generation,
            "reservation_stale", "Select the current session and generation")
    require(recovery or lease["expires"] > now,
            "reservation_expired", "Check pending effects and recover explicitly")


def _target(tree: dict) -> dict:
    return {key: tree[key] for key in ("work_id", "project_ref", "worktree_ref", "database", "revision")}


def claim_identity(tree: dict, request: dict, plan: dict | None) -> dict:
    """The original selection, independent of later facts, holder changes and expiry."""
    task_id = request.get("task_id")
    proposal = None
    if plan is not None:
        task = next((t for t in plan["tasks"] if t["task_id"] == task_id), None)
        require(task, "plan_task_not_found", "Select a task from this plan")
        proposal = task.get("bounded_change")
    return {
        "target": _target(tree),
        "session_ref": request["session_ref"], "generation": request["generation"],
        "kind": "task" if task_id else "general", "task_id": task_id,
        "plan": plan_reference(plan) if plan is not None else None,
        "proposal": proposal, "expected_version": request.get("expected_version"),
    }


def known_claim(lease: dict) -> bool:
    claim = lease.get("claim")
    if not isinstance(claim, dict) or claim.keys() != {
        "target", "session_ref", "generation", "kind", "task_id", "plan", "proposal", "expected_version"
    }:
        return False
    if claim["task_id"] != lease["task_id"] or claim["kind"] != ("task" if lease["task_id"] else "general"):
        return False
    plan, proposal = claim["plan"], claim["proposal"]
    if plan is None:
        return proposal is None and claim["expected_version"] is None
    return (bool(claim["task_id"]) and isinstance(plan, dict)
            and plan.keys() == {"plan_id", "plan_revision", "plan_digest"}
            and claim["expected_version"] is not None
            and (proposal is None or isinstance(proposal, dict)
                 and proposal.keys() == {"task_id", "proposal_revision", "proposal_digest"}))


def require_claim(lease: dict) -> None:
    require(known_claim(lease), "reservation_scope_unknown",
            "Reconcile pending effects, release the old reservation and claim again")


def check_scope(lease: dict, tree: dict, method: str, inputs: dict) -> dict | None:
    """Return the exact local proposal to verify before a task effect."""
    if method in RECOVERY_METHODS:
        return None
    require_claim(lease)
    claim = lease["claim"]
    require(claim["target"] == _target(tree), "reservation_scope_unknown", "Review the original checkout")
    if claim["kind"] == "general":
        return None
    plan, proposal = claim["plan"], claim["proposal"]
    if method in {"record_plan", "register_plan"}:
        payload = inputs.get("record", inputs.get("plan"))
        if isinstance(payload, dict) and plan and (
            payload.get("plan_id") == plan["plan_id"] and payload.get("plan_revision") == plan["plan_revision"]
            and (method == "register_plan" or payload.get("task_id") == claim["task_id"])
        ):
            return None
    if method in {"prepare_task", "approve_task", "execute_task"} and proposal:
        payload = inputs.get("payload", inputs)
        if (isinstance(payload, dict) and payload.get("task_id") == proposal["task_id"]
                and payload.get("proposal_revision") == proposal["proposal_revision"]):
            return proposal
    raise GovernanceError("reservation_task_mismatch", "Select the reserved proposal or claim general editing")


def change_lease(lease: dict, action: str, request: dict, now: int, ttl: int,
                 *, identity: dict | None = None) -> dict:
    """A clock can flag abandonment, never change the holder."""
    actor = request["session_ref"]
    holder = lease["holder"]
    if action == "claim":
        require(identity, "reservation_scope_unknown", "Select a complete claim")
        if holder:
            require(holder == actor, "checkout_reserved", "Another writer holds this checkout")
            require_claim(lease)
            require(request["generation"] == lease["generation"] - 1
                    and lease["claim"]["generation"] == request["generation"],
                    "reservation_stale", "Recheck ownership after a transfer")
            require(lease["claim"] == identity, "checkout_reserved",
                    "A different scope is reserved. Inspect work status")
            require(lease["expires"] > now, "reservation_expired", "Recover explicitly")
            return lease
        require(request["generation"] == lease["generation"],
                "reservation_stale", "Read the current generation before claiming")
    elif action == "recover":
        require(holder and lease["generation"] == request["generation"] and lease["expires"] <= now,
                "reservation_not_abandoned", "Check the holder, expiry and generation")
    else:
        check_writer(lease, actor, request["generation"], now, recovery=action == "release")
        if action == "release":
            return {"holder": None, "generation": lease["generation"] + 1, "task_id": None, "expires": 0}
        require_claim(lease)
        if action == "renew":
            return {**lease, "expires": now + ttl}
        if action == "transfer":
            require(request["to_session"] != holder, "same_session", "Choose a new participant")
            actor = request["to_session"]
    scope = {"claim": identity, "task_id": request.get("task_id")} if action == "claim" else lease
    return {**scope, "holder": actor, "generation": lease["generation"] + 1, "expires": now + ttl}
