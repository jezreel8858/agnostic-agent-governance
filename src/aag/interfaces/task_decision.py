"""Private CLI review. Only the existing approval service can record a decision."""

import json
import sys

from aag.application.service import inspect_task
from aag.domain.errors import GovernanceError
from aag.interfaces.presentation import human


def _terminal():
    if not all(stream and stream.isatty() for stream in (sys.stdin, sys.stderr, sys.stdout)):
        raise GovernanceError("terminal_required", "Review the proposal in a private terminal")


def _review(service, task_id, revision):
    report = inspect_task(service, task_id, revision)
    if (not report["is_current"] or report["approval"] is not None
            or report["status"] != "pending_approval" or report["inputs_changed"]
            or any(change["status"] != "matched" for change in report["changes"])):
        raise GovernanceError("task_review_unavailable", "Inspect the current proposal and its complete diff")
    return report


def decide(service, task_id, revision):
    """Show literal arguments and diff. Never hold a workspace lock while waiting."""
    _terminal()
    report = _review(service, task_id, revision)
    digest = report["proposal_digest"]
    receipt = {"task_id": task_id, "proposal_revision": revision, "proposal_digest": digest}
    preview = {"workspace": str(service.workspace), **{k: report[k] for k in (
        "project_id", "objective", "changes", "checks", "readiness", "risk", "limitations",
    )}, **receipt}
    # Preserve argument boundaries, literal backslashes, controls and trailing spaces.
    preview["checks"] = [
        {**check, "argv": json.dumps(check["argv"], ensure_ascii=True)}
        for check in report["checks"]
    ]
    print(human(preview), file=sys.stderr)
    print("The checks run with your OS permissions. This decision will not execute them.", file=sys.stderr)
    while True:
        _terminal()
        print("DETAILS / APPROVE / REFUSE / Enter to cancel > ", file=sys.stderr, end="", flush=True)
        try:
            choice = sys.stdin.readline()
        except (EOFError, KeyboardInterrupt):
            choice = ""
        if choice != "DETAILS\n":
            break
        print(json.dumps(report, indent=2, ensure_ascii=True), file=sys.stderr)
    if choice != "APPROVE\n":
        return {**receipt, "decision": "refused" if choice == "REFUSE\n" else "cancelled"}
    _terminal()
    current = _review(service, task_id, revision)
    if any(current[key] != report[key] for key in ("proposal_digest", "readiness", "risk")):
        raise GovernanceError("task_review_changed", "Review the changed proposal before deciding")
    approved = service.approve_task(task_id, revision, digest)
    return {**receipt, "decision": "approved", "status": approved["status"]}
