"""The single state-transition rule used by all application entry points."""

from __future__ import annotations

from typing import Any

from .errors import GovernanceError
from .serialization import canonical_json

STATES = frozenset({"pending_approval", "ready", "running", "succeeded", "failed", "needs_reconciliation"})
TERMINAL_STATES = frozenset({"succeeded", "failed"})
_TRANSITIONS = {
    "pending_approval": frozenset({"ready"}),
    "ready": frozenset({"running"}),
    "running": frozenset({"succeeded", "failed", "needs_reconciliation"}),
    "needs_reconciliation": TERMINAL_STATES,
    "succeeded": frozenset(),
    "failed": frozenset(),
}


def _has_evidence(evidence: Any) -> bool:
    if type(evidence) is str:
        return bool(evidence.strip())
    if type(evidence) is dict and evidence:
        try:
            canonical_json(evidence)
        except GovernanceError:
            return False
        return True
    return False


def transition(current: str, next_state: str, *, evidence: str | dict[str, Any] | None = None) -> str:
    """Validate one forward transition; uncertain effects cannot become executable again.

    The application authenticates the source and semantics of reconciliation evidence.
    This pure rule requires evidence to be present and representable.
    """
    if type(current) is not str or type(next_state) is not str or current not in STATES or next_state not in STATES:
        raise GovernanceError("unknown_lifecycle_state", "The lifecycle state is not recognized.")
    if (current == "pending_approval" and next_state == "failed"
            and type(evidence) is dict and evidence.get("source") == "local_operator"
            and evidence.get("decision") == "refused"):
        return next_state
    if next_state not in _TRANSITIONS[current]:
        raise GovernanceError("invalid_lifecycle_transition", f"Cannot transition from {current} to {next_state}.")
    if current == "needs_reconciliation" and not _has_evidence(evidence):
        raise GovernanceError("reconciliation_evidence_required", "Uncertain effects require external evidence before reconciliation.")
    return next_state


def can_transition(current: str, next_state: str, *, evidence: str | dict[str, Any] | None = None) -> bool:
    try:
        transition(current, next_state, evidence=evidence)
    except GovernanceError:
        return False
    return True
