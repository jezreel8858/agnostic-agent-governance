"""Advisory engineering guidance. No access to authorization or mutable state."""

import re

_CRITICAL = {
    "configuration": r"(^|/)(config|settings|\.github|\.aag)([./_]|$)|\.(toml|ini|ya?ml|cfg)$",
    "contract": r"(^|[/_.-])(contracts?|schema|api|proto)([/_.-]|$)",
    "persistence": r"(^|[/_.-])(sqlite3?|storage|persistence|database|db)([/_.-]|$)|\.sql$",
    "migration": r"(^|[/_.-])(migrations?|migrate|backfill)([/_.-]|$)",
    "policy": r"(^|[/_.-])(polic(y|ies)|auth|permissions|security|controls|authorization)([/_.-]|$)",
    "integration": r"(^|[/_.-])(integrations?|providers?|webhooks?|connectors?)([/_.-]|$)",
}
_GUIDANCE = {
    "low": ["Answer directly with the relevant source or check. No additional plan or checkpoint."],
    "standard": ["Confirm scope and acceptance criteria.", "Run focused checks and review the resulting evidence."],
    "high": ["Identify failure modes and request focused independent review.",
             "Check compatibility, negative cases and the recovery or rollback path.",
             "Resolve uncertain evidence and revalidate required controls before any effect."],
}


def assess_risk(*, scope, effect="write", uncertain=False, findings=(), controls_available=True,
                complexity=None, migration=False):
    """Derive a profile from facts. A complexity declaration can only raise concern."""
    paths = [p.casefold() for p in scope]
    reasons = []
    if effect == "external_write":
        reasons.append("external_effect")
    elif effect not in ("read", "write", "execute"):
        reasons.append("unknown_effect")
    if not paths:
        reasons.append("scope_unconfirmed")
    if effect != "read":
        reasons.extend(reason for reason, pattern in _CRITICAL.items()
                       if any(re.search(pattern, p) for p in paths))
    if uncertain:
        reasons.append("evidence_uncertain")
    if migration and "migration" not in reasons:
        reasons.append("migration")
    if not controls_available:
        reasons.append("controls_unavailable")
    if findings:
        reasons.append("test_integrity_signal")
    if complexity in {"high", "complex"}:
        reasons.append("declared_complexity")
    if reasons:
        profile = "high"
    elif effect == "read":
        reasons.append("bounded_read")
        profile = "low"
    else:
        reasons.append("bounded_" + effect)
        profile = "standard"
    return {"schema_version": "1", "profile": profile, "reasons": reasons,
            "recommendations": list(_GUIDANCE[profile]), "authority": "guidance_only"}


def plan_risk(plan, scope, reason, observed):
    """Additional plan facts may raise the proposal's risk but never clear a finding."""
    assessment = assess_risk(
        scope=scope, migration=bool(plan.get("migration")),
        complexity="high" if plan.get("risks") and plan.get("open_decisions") else None,
        controls_available=reason not in {"control_unavailable", "operation_denied"},
        uncertain=reason in {"stale", "inconsistent", "needs_reconciliation", "failed",
                             "protected_target", "observation_unavailable",
                             "running", "inconclusive", "plan_superseded"},
    )
    if not observed or assessment["profile"] != "high":
        return observed or assessment
    if observed["profile"] == "high":
        assessment["reasons"] = sorted(set(assessment["reasons"] + observed["reasons"]))
    return assessment
