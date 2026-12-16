"""Operator decisions over immutable snapshots. No host, provider or project state."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import contextmanager
from typing import Protocol

from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest
from aag.domain.skill_admission import admit, check_skill_id, scan
from aag.domain.skills import (
    POLICY_VERSION,
    Resource,
    check_digest,
    check_text,
    inventory,
    resource_digest,
    resources_for,
    risk_keys,
)


class SkillSource(Protocol):
    """One explicit selection. Fetch must stay within that resolved origin."""

    def resolve(self) -> dict: ...
    def fetch(self, resolved: dict) -> list[Resource]: ...


def snapshot(skill_id: str, source: SkillSource) -> tuple[dict, dict[str, bytes]]:
    check_skill_id(skill_id)
    resolved = source.resolve()
    rows, files = inventory(source.fetch(resolved))
    digest = resource_digest(rows)
    identity = {key: resolved[key] for key in ("kind", "origin", "path")}
    for value in identity.values():
        check_text(value, 4096)
    findings = scan(files)
    for row in rows:
        if row["kind"] == "excluded":
            findings.append({"code": "excluded_resource", "severity": "incompatible",
                             "resource": row["path"], "line": 1,
                             "reason": "Excluded from text snapshot. Review functional dependency."})
    revision = resolved["revision"]
    return {
        "schema_version": "1", "skill_id": skill_id, "source": identity,
        "source_revision": digest if revision == "local" else revision,
        "source_resources": rows, "source_digest": digest, "source_findings": findings,
        "admission_policy_version": POLICY_VERSION,
    }, files


def candidate(original: dict, files: dict[str, bytes], *, adapted: dict[str, bytes] | None,
              license_name: str, attribution: str, review: dict) -> tuple[dict, dict[str, bytes]]:
    """The review proposes a disposition for each material code, never approval."""
    check_text(license_name, 128)
    check_text(attribution, 512)
    if not files.get("LICENSE", b"").strip():
        raise GovernanceError("skill_license_required", "Include the original LICENSE in the source")
    if adapted is None and any(f["severity"] in {"blocking", "incompatible"}
                               for f in original["source_findings"]):
        raise GovernanceError("skill_adaptation_required", "Review and replace incompatible resources")
    proposal = dict(files if adapted is None else adapted)
    for name in ("LICENSE", "ATTRIBUTION"):
        if name in proposal and proposal[name] != files.get(name):
            raise GovernanceError("skill_notice_changed", "Preserve the original notices")
    proposal["LICENSE"] = files["LICENSE"]
    proposal["ATTRIBUTION"] = files.get("ATTRIBUTION", b"") + (attribution + "\n").encode()
    final = admit(original["skill_id"], proposal)
    findings = scan(final)
    if any(f["severity"] in {"blocking", "incompatible"} for f in findings):
        raise GovernanceError("skill_not_admissible", "Resolve incompatible final content")
    if set(review) != {"changes", "dependencies", "risks", "compatibility", "decisions"}:
        raise GovernanceError("skill_review_required", "Supply the complete review and dispositions")
    for key in ("changes", "dependencies", "risks", "compatibility"):
        check_text(review[key], 2000)
    decisions = review["decisions"]
    keys = risk_keys(original["source_findings"], findings)
    if not isinstance(decisions, dict) or set(decisions) != keys:
        raise GovernanceError("skill_findings_unresolved", "Required decisions: " + ", ".join(sorted(keys)))
    for value in decisions.values():
        check_text(value, 1000)
    rows, _ = inventory(resources_for(final))
    manifest = {
        **original, "snapshot_digest": canonical_digest(original),
        "method": "direct" if adapted is None else "adapted",
        "curated_resources": rows, "curated_digest": resource_digest(rows),
        "license": license_name, "attribution": attribution, "review": review,
        "findings": findings,
    }
    return validate("skill_manifest", manifest), final


def _entry(index: dict, skill_id: str, digest: str) -> dict:
    check_digest(digest)
    if digest not in index or index[digest]["skill_id"] != skill_id:
        raise GovernanceError("skill_not_found", "Unknown skill ID or digest")
    return index[digest]


def _status(entry: dict) -> str:
    if "revocation" in entry:
        return "revoked"
    if "approval" in entry:
        return "approved"
    return "reviewed" if entry["reviewed"] else "quarantined"


def _summary(entry: dict, manifest: dict) -> dict:
    keys = ("skill_id", "source", "source_revision", "source_digest", "curated_digest", "license")
    result = {key: manifest[key] for key in keys if key in manifest}
    result.update(digest=canonical_digest(manifest), status=_status(entry),
                  compatibility=manifest.get("review", {}).get("compatibility", "unreviewed"))
    if "revocation" in entry:
        result["reason"] = entry["revocation"]["reason"]
    elif "review" not in manifest:
        result["reason"] = sorted({"review_required"} | {
            f["code"] for f in manifest["source_findings"] if f["severity"] != "info"
        })
    return result


def _texts(files: dict[str, bytes]) -> dict[str, str]:
    return {k: v.decode("utf-8") for k, v in files.items()}


class SkillImports:
    def __init__(self, storage, now: Callable[[], str]):
        self.storage = storage
        self.now = now

    def _record(self, index: dict, manifest: dict, files: dict) -> dict:
        owner = canonical_digest(manifest["source"])
        skill_id = manifest["skill_id"]
        if any(r["skill_id"] == skill_id and r["owner"] != owner for r in index.values()):
            raise GovernanceError("skill_id_collision", "This ID already identifies another source")
        # Reserve enough index space for an approval and a future withdrawal
        # even at capacity. Reimport of a known digest remains idempotent.
        if len(index) >= 384 and canonical_digest(manifest) not in index:
            raise GovernanceError("skill_storage_limit", "Library holds at most 384 snapshots and versions")
        digest = self.storage.save(manifest, files)
        entry = index.setdefault(digest, {
            "skill_id": skill_id, "owner": owner, "reviewed": "review" in manifest,
        })
        return _summary(entry, manifest)

    def acquire(self, skill_id: str, source: SkillSource) -> dict:
        # Do not serialize network acquisition with unrelated revocations.
        original, files = snapshot(skill_id, source)
        with self.storage.transaction() as index:
            return self._record(index, original, files)

    def curate(self, skill_id: str, digest: str, review: dict, license_name: str,
               attribution: str, replacement: SkillSource | None = None) -> dict:
        adapted = None
        if replacement is not None:
            rows, adapted = inventory(replacement.fetch(replacement.resolve()))
            if len(rows) != len(adapted):
                raise GovernanceError("prohibited_skill_resource", "Remove excluded files from proposal")
        with self.storage.transaction() as index:
            if _status(_entry(index, skill_id, digest)) != "quarantined":
                raise GovernanceError("skill_snapshot_required", "Curate from the original snapshot")
            original = self.storage.manifest(digest)
            self._policy(original)
            source = self.storage.files(original["source_resources"])
            version, final = candidate(original, source, adapted=adapted, license_name=license_name,
                                       attribution=attribution, review=review)
            return self._record(index, version, final)

    def import_seed(self, seed: dict, source: SkillSource) -> dict:
        # Reconstruct, never install or trust a serialized decision.
        expected = validate("skill_manifest", seed["manifest"])
        original, files = snapshot(expected["skill_id"], source)
        adapted = {k: v.encode() for k, v in seed["curated"].items()
                   if k not in {"LICENSE", "ATTRIBUTION"}}
        version, final = candidate(original, files, adapted=adapted, license_name=expected["license"],
                                   attribution=expected["attribution"], review=expected["review"])
        if (version != expected or canonical_digest(version) != seed["digest"]
                or _texts(final) != seed["curated"]):
            raise GovernanceError("skill_integrity", "Seed differs from its reproducible manifest")
        with self.storage.transaction() as index:
            self._record(index, original, files)
            return self._record(index, version, final)

    @staticmethod
    def _policy(manifest: dict) -> None:
        if manifest["admission_policy_version"] != POLICY_VERSION:
            raise GovernanceError("skill_policy_changed", "Reimport under the current admission rules")

    def _verified(self, digest: str) -> tuple[dict, dict[str, bytes]]:
        manifest = validate("skill_manifest", self.storage.manifest(digest))
        self._policy(manifest)
        source = self.storage.files(manifest["source_resources"])
        final = self.storage.files(manifest["curated_resources"])
        original = self.storage.manifest(manifest["snapshot_digest"])
        adapted = None
        if manifest["method"] == "adapted":
            adapted = {k: v for k, v in final.items() if k not in {"LICENSE", "ATTRIBUTION"}}
        rebuilt, resources = candidate(original, source, adapted=adapted, license_name=manifest["license"],
                                       attribution=manifest["attribution"], review=manifest["review"])
        if rebuilt != manifest or final != resources:
            raise GovernanceError("skill_integrity", "Curated version failed reconstruction")
        return manifest, final

    def inspect(self, skill_id: str, digest: str, compare: str | None = None) -> dict:
        def inspect_version(key: str) -> dict:
            entry = _entry(index, skill_id, key)
            m = self.storage.manifest(key)
            return {"digest": key, "status": _status(entry), "facts": entry, "manifest": m,
                    "original": _texts(self.storage.files(m["source_resources"])),
                    "curated": _texts(self.storage.files(m.get("curated_resources", [])))}

        with self.storage.transaction() as index:
            result = inspect_version(digest)
            if compare:
                before = inspect_version(compare)
                result["previous"] = before
                left, right = before["manifest"], result["manifest"]
                for key in ("source_findings", "findings"):
                    a, b = left.get(key, []), right.get(key, [])
                    result[key + "_delta"] = {"new": [f for f in b if f not in a],
                                               "resolved": [f for f in a if f not in b]}
                result["changed"] = sorted(k for k in left.keys() | right.keys()
                                           if left.get(k) != right.get(k))
            return result

    def list_versions(self, skill_id: str | None = None, offset: int = 0) -> dict:
        if offset < 0:
            raise GovernanceError("invalid_offset", "Choose a nonnegative offset")
        with self.storage.transaction() as index:
            ids = sorted(k for k, r in index.items() if not skill_id or r["skill_id"] == skill_id)
            return {"total": len(ids), "offset": offset, "versions": [
                _summary(index[k], self.storage.manifest(k)) for k in ids[offset:offset + 20]
            ]}

    def approve(self, skill_id: str, digest: str, *, reviewed: bool, accept_risks: bool) -> dict:
        with self.storage.transaction() as index:
            entry = _entry(index, skill_id, digest)
            if _status(entry) not in {"approved", "reviewed"} or not reviewed or not accept_risks:
                raise GovernanceError("skill_approval_denied", "Review final bytes and accept recorded risks")
            manifest, _ = self._verified(digest)
            entry.setdefault("approval", {"digest": digest, "at": self.now(), "accepted_risks": True})
            return _summary(entry, manifest)

    def revoke(self, skill_id: str, digest: str, reason: str) -> dict:
        check_text(reason, 512)
        with self.storage.transaction() as index:
            entry = _entry(index, skill_id, digest)
            if "approval" not in entry:
                raise GovernanceError("skill_not_approved", "Expected an approved version")
            entry.setdefault("revocation", {"at": self.now(), "reason": reason})
            return {"skill_id": skill_id, "digest": digest, "status": "revoked",
                    "reason": entry["revocation"]["reason"]}

    @contextmanager
    def selection(self, selectors: list[str], *, snapshot=False):
        if not 1 <= len(selectors) <= 16:
            raise GovernanceError("skill_selection_limit", "Select 1 to 16 exact versions")
        transaction = self.storage.transaction(snapshot=True) if snapshot else self.storage.transaction()
        with transaction as index:
            selected = {}
            for selector in sorted(selectors):
                skill_id, _, digest = selector.partition("@")
                check_skill_id(skill_id)
                if skill_id in selected:
                    raise GovernanceError("skill_id_collision", "Select one version per ID")
                entry = _entry(index, skill_id, digest)
                if _status(entry) == "revoked":
                    raise GovernanceError("skill_revoked", skill_id)
                if (entry.get("approval", {}).get("digest") != digest
                        or entry["approval"].get("accepted_risks") is not True):
                    raise GovernanceError("skill_not_approved", skill_id)
                manifest, final = self._verified(digest)
                if manifest["skill_id"] != skill_id:
                    raise GovernanceError("skill_integrity", "Selection identity mismatch")
                selected[skill_id] = (manifest, _texts(final))
            yield selected
