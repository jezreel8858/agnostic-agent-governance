"""Compact external observations for one project. No fetching, decoding or authority."""

import re
from dataclasses import dataclass
from typing import Literal, Mapping, get_args

from .work import require

State = Literal["listed", "received", "read", "partial", "omitted", "unavailable"]
Identity = tuple[str, str]


def compare_field(before: dict, after: dict, name: str) -> Literal["changed", "unchanged", "revalidate"]:
    """An equal prefix cannot establish equality, even when both excerpts are available."""
    def observed(item):
        # Older providers omit coverage entirely. Preserve a present value, never infer
        # a known empty field from an absent key or from an incomplete coverage map.
        if "coverage" not in item:
            return name in item
        coverage = item["coverage"].get(name)
        return coverage == "empty" or (coverage == "read" and name in item)

    if not observed(before) or not observed(after):
        return "revalidate"
    return "unchanged" if before.get(name) == after.get(name) else "changed"

# Defence in depth for summaries. The producer must still minimise and redact
# proprietary data before building a record. Never put input text in errors.
_UNSAFE = re.compile(
    r"[\x00-\x1f\x7f]|://|data:|-----BEGIN|\b(?:bearer|basic)\s+\S+|"
    r"(?:token|password|secret|api[_-]?key|authorization|cookie)\s*[:=]|"
    r"[A-Za-z0-9+/]{100,}",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Evidence:
    origin: str
    identifier: str
    revision: str
    project_id: str
    scope: str
    state: State
    facts: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    decisive: bool = False
    criteria: tuple[str, ...] = ()

    def __post_init__(self):
        require(self.state in get_args(State) and type(self.decisive) is bool
                and all(isinstance(values, tuple) and len(values) <= 16
                        for values in (self.facts, self.limitations, self.criteria)),
                "invalid_evidence", "Choose a supported state and compact summary")
        parts = (self.origin, self.identifier, self.project_id, self.scope,
                 *self.facts, *self.limitations, *self.criteria)
        if self.revision != "":
            parts += (self.revision,)
        require(all(isinstance(s, str) and s.strip() and len(s) <= 512
                    and not _UNSAFE.search(s) for s in parts)
                and sum(len(s.encode()) for s in parts) <= 4096,
                "invalid_evidence", "Use short sanitised observations and opaque references")
        require(not self.facts or self.state in {"read", "partial"},
                "unread_evidence", "Only report facts actually inspected")
        require(self.state == "read" or self.limitations,
                "evidence_gap", "Describe the limit and its impact")

    @property
    def identity(self) -> Identity:
        return self.origin, self.identifier


@dataclass(frozen=True)
class EvidenceSelection:
    current: tuple[Evidence, ...]
    refresh: tuple[Evidence, ...]
    affected_criteria: tuple[str, ...]


def reuse_evidence(
    project_id: str,
    records: tuple[Evidence, ...],
    revisions: Mapping[Identity, str],
) -> EvidenceSelection:
    """Revalidate only records for the same scope, using fresh revisions from the caller."""
    current, refresh, affected, seen = [], [], set(), set()
    for record in records:
        require(record.project_id == project_id, "evidence_project", "Check the project binding")
        require(record.identity not in seen, "evidence_conflict", "Select one revision per source")
        seen.add(record.identity)
        fresh = bool(record.revision) and record.revision == revisions.get(record.identity)
        if fresh and record.state in {"read", "partial"}:
            current.append(record)
        else:
            refresh.append(record)
        if record.decisive and (record.state != "read" or not fresh):
            affected.update(record.criteria)
    return EvidenceSelection(tuple(current), tuple(refresh), tuple(sorted(affected)))
