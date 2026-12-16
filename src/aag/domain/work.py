"""Decisions over immutable work references. A reservation is never approval."""

from aag.domain.errors import GovernanceError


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


def change_lease(lease: dict, action: str, request: dict, now: int, ttl: int) -> dict:
    """A clock can flag abandonment, never change the holder."""
    actor = request["session_ref"]
    holder = lease["holder"]
    task = request.get("task_id")
    if action == "claim":
        if holder:
            require(holder == actor and lease["task_id"] == task,
                    "checkout_reserved", "Another reservation exists. Inspect work status")
            require(request["generation"] == lease["generation"] - 1 and lease.get("claimed"),
                    "reservation_stale", "Recheck ownership after a transfer")
            require(lease["expires"] > now, "reservation_expired", "Recover explicitly")
            return lease
        require(request["generation"] == lease["generation"],
                "reservation_stale", "Read the current generation before claiming")
    elif action == "recover":
        require(holder and lease["generation"] == request["generation"] and lease["expires"] <= now,
                "reservation_not_abandoned", "Check the holder, expiry and generation")
    else:
        check_writer(lease, actor, request["generation"], now, recovery=action == "release")
        if action == "renew":
            return {**lease, "expires": now + ttl}
        if action == "transfer":
            require(request["to_session"] != holder, "same_session", "Choose a new participant")
            actor = request["to_session"]
    release = action == "release"
    return {"holder": None if release else actor, "generation": lease["generation"] + 1,
            "claimed": action == "claim",
            "proposal": request.get("proposal") if action == "claim" else lease.get("proposal"),
            "task_id": None if release else task if action == "claim" else lease["task_id"],
            "expires": 0 if release else now + ttl}
