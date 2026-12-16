"""Findings contain controlled labels and identifiers, never untrusted text or commands."""

from dataclasses import dataclass, field

from .errors import GovernanceError
from .skill_admission import admit, scan

_REVIEW = "Inspect the exact version and its review before distribution."
_WITHDRAW = "Disable discovery, review local edits, withdraw this copy manually and restart affected sessions."


@dataclass
class SkillAudit:
    catalog: str = "disabled"
    versions: dict = field(default_factory=dict)
    findings: list = field(default_factory=list)
    checked_skills: int = 0

    def flag(self, skill_id, digest, status, rule, evidence, action=_REVIEW, severity="high"):
        self.findings.append({"skill_id": skill_id, "digest": digest, "status": status, "rule": rule,
                              "severity": severity, "evidence": evidence, "action": action})

    def installed(self, name: str, digest: str, external: bool, present: bool) -> str:
        self.checked_skills += 1
        if not external:
            return "canonical"
        owner, status = self.versions.get(digest, (None, "unknown"))
        if not present:
            return status
        if self.catalog in {"disabled", "unavailable", "invalid"}:
            self.flag(name, digest, status, "catalog_unverified", "Cannot establish current approval.",
                      "Check the operator catalog before use.", "warning")
        elif owner is None:
            self.flag(name, digest, status, "orphaned_copy", "Recorded digest is absent from the catalog.", _WITHDRAW)
        elif owner != name:
            self.flag(name, digest, status, "identity_conflict", "Catalog and projection IDs differ.", _WITHDRAW)
        elif status == "revoked":
            self.flag(name, digest, status, "revoked_copy", "A distributed resource remains after revocation.", _WITHDRAW)
        elif status != "approved":
            self.flag(name, digest, status, "unapproved_copy", "The installed version lacks valid approval.", _WITHDRAW)
        return status

    def scan_local(self, name: str, digest: str, status: str, files: dict[str, bytes]):
        """Only changed external copies require a new textual admission check."""
        try:
            issues = scan(files)
            if any(item["severity"] in {"incompatible", "blocking"} for item in issues):
                self.flag(name, digest, status, "scanner_blocked", "Current bytes violate textual admission.", _WITHDRAW)
            elif any(item["severity"] == "risk" for item in issues):
                self.flag(name, digest, status, "scanner_risk", "Current guidance needs renewed review.",
                          severity="warning")
            if admit(name, files) != files:
                self.flag(name, digest, status, "identity_conflict", "The installed metadata differs from its ID.")
        except GovernanceError as exc:
            rule = "identity_conflict" if exc.code == "skill_identity_mismatch" else "incompatible_copy"
            self.flag(name, digest, status, rule, "The installed text does not pass admission.", _WITHDRAW)

    def result(self, target: str | None, base: str | None) -> dict:
        limitations = [
            "Local observation only. No remote origin or live host was inspected.",
            "Only inventory-bound copies and their direct resources are covered.",
            "Review every removal manually. This report never grants approval.",
        ]
        if self.catalog != "enabled":
            limitations.append("Current catalog approval could not be established.")
        # Prioritize actionable revocations even if a large catalog contains many advisory findings.
        findings = sorted(self.findings, key=lambda row: (row["rule"] != "revoked_copy",
                          {"high": 0, "warning": 1, "info": 2}[row["severity"]]))
        return {
            "schema_version": "1", "host": target, "inventory_digest": base, "catalog": self.catalog,
            "status": "findings" if findings else "passed" if self.catalog == "enabled" else "not_verified",
            "checked_versions": len(self.versions), "checked_skills": self.checked_skills,
            "findings": findings[:1024], "omitted_findings": max(0, len(findings) - 1024),
            "limitations": limitations,
        }
