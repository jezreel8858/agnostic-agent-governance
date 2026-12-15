"""Optional small status views. Preserve decision facts and explicit full lookup keys."""

from __future__ import annotations

from aag.domain.errors import GovernanceError


def compact(view: str) -> bool:
    if view not in ("compact", "full"):
        raise GovernanceError("invalid_status_view", "Use full or compact")
    return view == "compact"


def _pick(data: dict, *names: str) -> dict:
    return {key: data[key] for key in names if key in data}


def _limitations(analysis: dict) -> dict:
    citations = analysis.get("citations", [])
    return {
        **_pick(analysis, "gaps", "semantic_support", "truncated", "current_verification"),
        "citations": len(citations),
        "citation_details_omitted": analysis.get("metrics", {}).get("citation_details_omitted", 0),
        "citation_statuses": [c.get("verification", {}).get("status", "not_verified") for c in citations],
    }


def run_summary(run: dict) -> dict:
    observed = run.get("result") or {}
    verification = observed.get("verification") or {}
    result = _pick(observed, "outcome", "reason", "error")
    if verification:
        result["verification"] = _pick(verification, "kind", "independently_verified", "authority")
    if analysis := verification.get("analysis"):
        result["historical_analysis"] = _limitations(analysis)
    checks = [_pick(item, "check", "exit_code") for item in observed.get("evidence", [])
              if item.get("kind") == "command_result"]
    if checks:
        result["checks"] = checks
    return {
        **_pick(run, "schema_version", "run_id", "request_id", "request_digest", "status",
                "revision", "decision", "reconciliation"),
        **_pick(run["request"], "capability", "effect"),
        "authorization_id": (run["authorization"] or {}).get("authorization_id"),
        "result": result or None, "validity": "historical",
        "details": {"operation": "run_status", "run_id": run["run_id"], "view": "full"},
    }


def task_summary(report: dict) -> dict:
    return {
        **_pick(report, "schema_version", "task_id", "proposal_revision", "proposal_digest",
                "is_current", "status", "revision"),
        "approval_recorded": report["approval"] is not None,
        "completion_recorded": report["completion"] is not None,
        "current_verification": _pick(report["current_verification"], "valid", "reasons", "observed_at"),
        "runs": [{**entry, "run": run_summary(entry["run"])} for entry in report["runs"]],
        "details": {"operation": "task_status", "view": "full",
                    **_pick(report, "task_id", "proposal_revision")},
    }


def consultation_summary(report: dict) -> dict:
    consultation = report["consultation"]
    analysis = consultation["analysis"]
    return {
        **_pick(report, "schema_version", "status"),
        "run": run_summary(report["run"]),
        "consultation": {
            **_pick(consultation, "task_id", "task_revision", "question_digest", "scope_digest",
                    "current_verification", "authority"),
            "analysis": _limitations(analysis) if analysis else None,
        },
        "details": {"operation": "consultation_status", "run_id": report["run"]["run_id"], "view": "full"},
    }
