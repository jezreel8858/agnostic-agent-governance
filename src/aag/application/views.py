"""Optional small status views. Preserve decision facts and explicit full lookup keys."""

from __future__ import annotations

from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.tasks import verification_binding


def verification_reuse(report: dict) -> dict:
    """Project an already checked task. This view cannot authorize or schedule a retry."""
    proposal = report["proposal"]
    checks = [op["request"]["parameters"]["check"] for op in proposal["operations"]
              if op["role"] == "verify"]
    current = report["current_verification"]
    reasons = set(current["reasons"])
    runs = [entry["run"] for entry in report["runs"] if entry["role"] == "verify"]
    if report["completion"] and any(
        not (run["result"] or {}).get("verification", {}).get("task_inputs", {}).get("workspace_binding")
        for run in runs
    ):
        # Old successful completions remain historical; no retroactive attribution.
        reasons.add("verification_scope_unknown")
    valid = report["status"] == "completed" and current["valid"] and not reasons
    repeat = (not valid and report["is_current"] and report["completion"] is not None
              and "workspace_has_unresolved_effects" not in reasons
              and report["status"] not in {"running", "needs_reconciliation"})
    return validate("verification_reuse", {
        "schema_version": "1", "authority": "evidence_only", "reusable": valid,
        "binding": verification_binding(report),
        "scope": {**_pick(proposal, "project_digest", "policy_digest", "workflow_digest"),
                  "file_count": len(proposal["expected_manifest"]["files"]), "checks": checks},
        "run_ids": [run["run_id"] for run in runs] if valid else [],
        "invalidations": sorted(reasons), "repeat_checks": checks if repeat else [],
        "limitations": ["declared_inputs_only", "no_environment_attestation", "revalidate_before_effect"],
    })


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
        "reuse": verification_reuse(report),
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
