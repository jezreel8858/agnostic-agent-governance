"""Pure rules for advisory engineering documents, independent of execution and policy."""

from __future__ import annotations

import re

from aag.domain.errors import GovernanceError
from aag.domain.scope import validate_relative_target
from aag.domain.serialization import canonical_digest, canonical_json

KINDS = ("memory", "specification")
MAX_BYTES = 65_536
MAX_REVISION = 2_147_483_647


def identity(kind: str, document_id: str, revision: int | None = None) -> None:
    if (kind not in KINDS or type(document_id) is not str
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,95}", document_id)
            or revision is not None and (type(revision) is not int or not 1 <= revision <= MAX_REVISION)):
        raise GovernanceError("invalid_document_identity", "Check kind, document ID and revision")


def _index(items: list[dict]) -> dict[str, dict]:
    indexed = {item["id"]: item for item in items}
    if len(indexed) != len(items):
        raise GovernanceError("duplicate_document_id", "Requirement and criterion IDs must be unique in their scope")
    return indexed


def check_document(document: dict) -> None:
    identity(document["kind"], document["id"], document["revision"])
    if len(canonical_json(document).encode()) > MAX_BYTES:
        raise GovernanceError("document_too_large", "Document exceeds 64 KiB")
    for path in document.get("inputs", []):
        validate_relative_target(path)
    if document["kind"] == "specification":
        for item in _index(document["requirements"]).values():
            _index(item["criteria"])


def reference(namespace: str, document: dict, observation: dict) -> dict:
    return {
        "schema_version": "1", "kind": document["kind"], "id": document["id"],
        "revision": document["revision"],
        "digest": canonical_digest({"namespace": namespace, "document": document, "inputs": observation}),
    }


def state(events: list[dict]) -> str:
    actions = {event["action"] for event in events}
    if "withdraw" in actions:
        return "withdrawn"
    if "supersede" in actions:
        return "superseded"
    if actions.intersection({"accept", "replace"}):
        return "accepted"
    return "reviewed" if "review" in actions else "proposed"


def decision(action: str, note: str, events: list[dict], revision: int,
             latest: int, current: int | None) -> bool:
    """Return False only for a retry of the same decision in the same state."""
    if action not in ("review", "accept", "replace", "withdraw"):
        raise GovernanceError("invalid_document_action", "Unknown document action")
    if (type(note) is not str or len(note) > 1024 or action == "review" and not note.strip()):
        raise GovernanceError("invalid_document_note", "Review requires a nonempty note of at most 1024 characters")
    status = state(events)
    prior = next((event for event in events if event["action"] == action), None)
    if prior and prior["note"] == note and (
        (action == "withdraw" and status == "withdrawn")
        or (action in ("accept", "replace") and revision == current)
        or (action == "review" and status == "reviewed" and revision == latest)
    ):
        return False
    if action == "withdraw":
        if status == "accepted" and revision == current:
            return True
    elif revision == latest and status in ("proposed", "reviewed") and prior is None:
        if (action == "review" or (action == "accept" and current is None)
                or (action == "replace" and current is not None)):
            return True
    raise GovernanceError("document_conflict", "Inspect the latest proposal and current accepted revision")


def _criteria(requirements: dict[str, dict]) -> dict[str, dict]:
    return {f"{rid}/{criterion['id']}": criterion
            for rid, item in requirements.items() for criterion in item["criteria"]}


def traceability(document: dict) -> dict:
    criteria = _criteria(_index(document["requirements"]))
    gaps = {key: [name for name in ("tests", "evidence") if not criterion[name]]
            for key, criterion in criteria.items() if not criterion["tests"] or not criterion["evidence"]}
    return {
        "validation": "not_verified", "traceability_gaps": gaps,
        "missing_links": [name for name in ("plans", "tasks") if not document[name]],
    }


def compare(before: dict, after: dict, *, inputs_changed: bool = False) -> dict:
    """Stable identifiers, not list order, determine traceability across revisions."""
    fields = sorted(key for key in before.keys() | after.keys()
                    if key not in ("requirements", "revision") and before.get(key) != after.get(key))
    if after["kind"] == "memory":
        return {"changed_fields": fields}
    left = _index(before["requirements"])
    right = _index(after["requirements"])
    common = left.keys() & right.keys()
    changed = {rid for rid in common if any(
        left[rid][key] != right[rid][key] for key in ("text", "rules")
    )}
    old = _criteria(left)
    new = _criteria(right)
    modified = {key for key in old.keys() & new.keys() if old[key] != new[key]}
    changed_ids = changed | {key.partition("/")[0] for key in modified | (new.keys() ^ old.keys())}
    affected = set(modified) | (old.keys() ^ new.keys())
    affected.update(key for key in new if key.partition("/")[0] in changed)
    if inputs_changed or set(fields).intersection({"objective", "scope", "dependencies", "inputs", "limitations"}):
        affected.update(new)
    return {
        "changed_fields": fields,
        "added_requirements": sorted(right.keys() - left.keys()),
        "removed_requirements": sorted(left.keys() - right.keys()),
        "changed_requirements": sorted(changed_ids & common),
        "added_criteria": sorted(new.keys() - old.keys()),
        "removed_criteria": sorted(old.keys() - new.keys()),
        "changed_criteria": sorted(modified),
        "needs_revalidation": sorted(affected & new.keys()),
        "affected_evidence": sorted({item for key in affected for mapping in (old, new)
                                     for item in mapping.get(key, {}).get("evidence", [])}),
        **traceability(after),
    }
