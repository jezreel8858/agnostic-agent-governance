"""Explicit operator review and narrow, advisory retrieval of workspace documents."""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol

from aag.contracts.validation import validate
from aag.domain.documents import (
    KINDS,
    MAX_REVISION,
    check_document,
    compare,
    identity,
    state,
    traceability,
)
from aag.domain.errors import GovernanceError
from aag.domain.scope import is_protected_target
from aag.domain.serialization import canonical_json

_LIMITS = [
    "Operator acceptance is local. Provenance, validity conditions and linked evidence are declarations.",
    "Only listed file snapshots can be checked here. References do not prove execution or coverage.",
]


def _reference(ref):
    ref = validate("reviewed_document_ref", ref)
    identity(ref["kind"], ref["id"], ref["revision"])
    return ref


def _summary(item, freshness):
    payload = item["document"]
    return {
        "reference": item["reference"], "subject": payload["subject"], "scope": payload["scope"],
        "freshness": freshness, "validation": "not_verified", "authority": "advisory_only",
    }


class DocumentStore(Protocol):
    def get(self, kind: str, document_id: str, revision: int | None = None) -> dict: ...
    def propose(self, payload: dict, observation: dict, expected: int, now: str) -> dict: ...
    def decide(self, ref: dict, action: str, note: str, now: str) -> str: ...
    def page(self, kind: str, document_id: str | None, subject: str | None, scope: str | None,
             limit: int, offset: int) -> tuple[list[dict], bool]: ...


@dataclass(frozen=True)
class Documents:
    store: DocumentStore
    lock: AbstractContextManager
    observe: Callable
    now: Callable
    protected: Callable

    def _observe(self, document):
        paths = document.get("inputs", [])
        if paths:
            protected = self.protected()
            if any(is_protected_target(path, protected) for path in paths):
                raise GovernanceError("protected_target", "Do not use protected paths as document inputs")
        return self.observe(paths)

    def _freshness(self, item, observations=None):
        if not item["document"].get("inputs"):
            return "not_verified"
        paths = tuple(sorted(item["document"]["inputs"]))
        try:
            if observations is not None and paths in observations:
                current = observations[paths]
            else:
                current = self._observe(item["document"])
                if observations is not None:
                    observations[paths] = current
        except (OSError, GovernanceError):
            return "unavailable"
        return "current" if item["observation"] == current else "stale"

    def propose(self, payload: dict, expected_revision: int = 0) -> dict:
        kind = payload.get("kind") if type(payload) is dict else None
        if kind not in KINDS:
            raise GovernanceError("invalid_document_kind", "Use memory or specification")
        document = validate(kind, payload)
        check_document(document)
        if (type(expected_revision) is not int or not 0 <= expected_revision < MAX_REVISION
                or document["revision"] != expected_revision + 1):
            raise GovernanceError("document_conflict", "The proposal must follow the expected revision")
        with self.lock:
            observed = self._observe(document)
            if not all(row["exists"] for row in observed["files"]):
                raise GovernanceError("document_input_missing", "Every tracked input must exist at proposal")
            ref = self.store.propose(document, observed, expected_revision, self.now())
            return {"reference": ref, "authority": "advisory_only"}

    def inspect(self, kind: str, document_id: str, revision: int | None = None) -> dict:
        identity(kind, document_id, revision)
        item = self.store.get(kind, document_id, revision)
        result = {**item, **_summary(item, self._freshness(item)),
                  "state": state(item["history"]), "limitations": list(_LIMITS)}
        if kind == "specification":
            result.update(traceability(item["document"]))
        return result

    def decide(self, reference: dict, action: str, note: str = "") -> dict:
        ref = _reference(reference)
        with self.lock:
            if action in ("accept", "replace"):
                item = self.store.get(ref["kind"], ref["id"], ref["revision"])
                if ref != item["reference"]:
                    raise GovernanceError("document_digest_mismatch", "Inspect the exact revision and digest")
                if self._freshness(item) in ("stale", "unavailable"):
                    raise GovernanceError("stale_document", "Revisit inputs and propose a fresh revision")
            status = self.store.decide(ref, action, note, self.now())
            return {"reference": ref, "state": status, "authority": "advisory_only"}

    def query(self, kind: str, subject: str | None = None, scope: str | None = None,
              document_id: str | None = None, limit: int = 10, offset: int = 0) -> dict:
        if kind not in KINDS or (type(limit) is not int or not 1 <= limit <= 20
                                 or type(offset) is not int or not 0 <= offset <= MAX_REVISION):
            raise GovernanceError("invalid_document_query", "Use 1–20 items and a nonnegative offset")
        if document_id is not None:
            identity(kind, document_id)
        for value in (subject, scope):
            if value is not None and (type(value) is not str or not value.strip() or len(value) > 160):
                raise GovernanceError("invalid_document_query", "Check subject and scope (1–160 characters)")
        page, more = self.store.page(kind, document_id, subject, scope, limit, offset)
        items = []
        observations = {}
        for item in page:
            freshness = self._freshness(item, observations)
            if freshness in ("stale", "unavailable"):
                continue
            summary = _summary(item, freshness)
            if document_id is not None:
                summary["document"] = item["document"]
            items.append(summary)
        return {
            "items": items, "has_more": more, "next_offset": offset + limit if more else None,
            "excluded_stale_or_unavailable": len(page) - len(items),
            "authority": "advisory_only", "limitations": list(_LIMITS),
        }

    def current(self, kind: str, document_id: str) -> dict:
        page = self.query(kind, document_id=document_id)
        if not page["items"]:
            raise GovernanceError("document_not_current", "No current, available accepted revision")
        return {**page["items"][0], "state": "accepted", "limitations": page["limitations"]}

    def reference_current(self, reference: dict) -> bool:
        ref = _reference(reference)
        page = self.query(ref["kind"], document_id=ref["id"])
        return bool(page["items"] and page["items"][0]["reference"] == ref)

    def revalidate(self, reference: dict) -> dict:
        ref = _reference(reference)
        item = self.inspect(ref["kind"], ref["id"], ref["revision"])
        if ref != item["reference"]:
            raise GovernanceError("document_digest_mismatch", "Inspect the exact revision and digest")
        return {**_summary(item, item["freshness"]), "state": item["state"],
                "current": item["state"] == "accepted" and item["freshness"] in ("not_verified", "current"),
                "limitations": item["limitations"]}

    def compare(self, kind: str, document_id: str, before: int, after: int) -> dict:
        identity(kind, document_id, before)
        identity(kind, document_id, after)
        if not before or not after or before >= after:
            raise GovernanceError("invalid_document_revision", "Select an earlier and a later revision")
        old = self.store.get(kind, document_id, before)
        new = self.store.get(kind, document_id, after)
        changed = old["observation"] != new["observation"]
        return {"before": old["reference"], "after": new["reference"], "authority": "advisory_only",
                "inputs_changed": changed, **compare(old["document"], new["document"], inputs_changed=changed)}

    def export(self, kind: str, document_id: str, revision: int | None = None,
               *, markdown: bool = False) -> dict:
        identity(kind, document_id, revision)
        item = self.store.get(kind, document_id, revision)
        if not markdown:
            return item["document"]
        # Indentation renders even hostile Markdown as literal data.
        body = canonical_json(item["document"])
        return {"markdown": f"# {kind} · {document_id} · {item['reference']['revision']}\n\n"
                            f"Documento consultivo. Não autoriza efeitos.\n\n    {body}\n"}
