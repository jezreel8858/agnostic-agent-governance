"""Public diagnostic items and deterministic status aggregation."""

from aag.contracts.validation import validate


def item(report, component, code, status, evidence, impact, remediation):
    report["items"].append(dict(component=component, code=code, status=status, evidence=evidence,
                                impact=impact, remediation=remediation))


def aggregate(report):
    states = {entry["status"] for entry in report["items"]}
    report["status"] = "failed" if "failed" in states else "warning" if "warning" in states else "ok"
    return validate("doctor", report)
