"""Closed, provider-independent vocabulary for individual work items."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Protocol

from .errors import GovernanceError

WRITES = ("work_item.create", "work_item.update", "work_item.comment")
READS = ("work_item.read", "work_item.search")
ITEM_CAPABILITIES = READS + WRITES
READ_FIELDS = frozenset({
    "summary", "description", "status", "requirements", "criteria", "parent",
    "dependencies", "children", "comments", "attachments", "item_type",
})
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_DIGEST = re.compile("[0-9a-f]{64}")
_SENSITIVE = re.compile(
    r"(?i)(?:\b(?:bearer|basic)\s+[a-z0-9.+/_=-]{6,}|"
    r"(?:token|password|secret|authorization|api[-_]?key|senha)\s*[:=]|"
    r"https?://[^\s/]*@|https?://\S*\?|data:[^,]*;base64|-----BEGIN .*PRIVATE KEY|"
    r"\b(?:gh[pousr]_|github_pat_|xox[baprs]-)[a-z0-9_-]{8,})"
)


class WorkItemError(ValueError):
    """An adapter reports only a stable code, never provider response text."""


@dataclass(frozen=True)
class WorkItemPolicy:
    instance: str
    connection_id: str
    projects: tuple[str, ...]
    item_types: tuple[str, ...]
    operations: tuple[str, ...]
    fields: tuple[str, ...]
    fingerprint: str
    reader_id: str = ""


@dataclass(frozen=True)
class WorkItemChange:
    action: str
    project: str
    key: str = ""
    item_type: str = ""
    parent: str = ""
    fields: dict[str, str] = field(default_factory=dict)
    audience: str = ""


@dataclass(frozen=True)
class WorkItemQuery:
    project: str
    key: str = ""
    text: str = ""
    fields: tuple[str, ...] = ()
    limit: int = 5


@dataclass(frozen=True)
class TargetState:
    revision: str = ""
    fields: dict[str, str] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    atomic: bool = False


@dataclass(frozen=True)
class MutationReceipt:
    key: str
    comment_id: str = ""


class WorkItemProvider(Protocol):
    @property
    def policy(self) -> WorkItemPolicy: ...
    def collect(self, query: WorkItemQuery) -> dict[str, Any]: ...
    def inspect(self, change: WorkItemChange) -> TargetState: ...
    def mutate(self, change: WorkItemChange, state: TargetState) -> MutationReceipt: ...
    def verify(self, change: WorkItemChange, receipt: MutationReceipt) -> bool: ...


def check(condition: object, code: str = "invalid_work_item") -> None:
    if not condition:
        raise GovernanceError(code, "Confira operação, conteúdo, revisão e limites do item.")


def identifier(value: object) -> str:
    check(isinstance(value, str) and IDENTIFIER.fullmatch(value))
    return value


def contains_sensitive(value: str) -> bool:
    return bool(_SENSITIVE.search(value))


def safe_text(value: str, limit: int = 32768) -> str:
    check(type(value) is str and value.strip() and len(value) <= limit
          and all(c >= " " or c in "\t\n\r" for c in value)
          and not contains_sensitive(value), "unsafe_item_content")
    return value


def parse_change(data: dict) -> WorkItemChange:
    check(type(data) is dict and {"action", "project", "fields"} <= data.keys()
          <= {"action", "project", "fields", "key", "item_type", "parent", "audience"})
    change = WorkItemChange(**data)
    identifier(change.project)
    check(type(change.fields) is dict and change.fields)
    for name, value in change.fields.items():
        safe_text(value, 255 if name == "summary" else 32768)
    for value in (change.key, change.parent):
        if value != "":
            identifier(value)
    if change.action == "comment":
        check(change.key and change.audience in ("public", "internal")
              and change.parent == change.item_type == "" and set(change.fields) == {"body"})
    else:
        check(change.audience == "" and change.fields.keys() <= {"summary", "description"})
        if change.action == "create":
            safe_text(change.item_type, 128)
            check(change.key == "" and "summary" in change.fields)
        else:
            check(change.action == "update" and change.key and change.item_type == change.parent == "")
    return change


def parse_query(data: dict, action: str) -> WorkItemQuery:
    check(type(data) is dict and "project" in data
          and data.keys() <= {"project", "key", "text", "fields", "limit"})
    fields = data.get("fields", [])
    check(type(fields) is list and all(type(f) is str and f in READ_FIELDS for f in fields)
          and len(set(fields)) == len(fields))
    query = WorkItemQuery(**{**data, "fields": tuple(fields)})
    identifier(query.project)
    check(type(query.limit) is int and 1 <= query.limit <= 25)
    if action == "read":
        identifier(query.key)
        check(query.text == "")
    else:
        check(action == "search" and query.key == "")
        safe_text(query.text, 200)
    return query


def validate_scope(capability: str, parameters: dict) -> None:
    """Validate the sealed scope even for direct policy evaluation."""
    common = {"instance", "connection_id", "configuration", "binding"}
    for key in ("instance", "connection_id"):
        safe_text(parameters.get(key), 256)
    for key in ("configuration", "binding"):
        value = parameters.get(key)
        check(type(value) is str and _DIGEST.fullmatch(value))
    if capability in READS:
        check(parameters.keys() == common | {"query", "criteria"})
        parse_query(parameters["query"], capability.split(".")[1])
        criteria = parameters["criteria"]
        check(type(criteria) is list and len(criteria) <= 32)
        for value in criteria:
            check(len(identifier(value)) <= 80)
        check(len(set(criteria)) == len(criteria))
        return
    check(parameters.keys() == common | {"change", "before", "expires_at"})
    check(type(parameters["expires_at"]) is int and parameters["expires_at"] > 0)
    change = parse_change(parameters["change"])
    check(capability == "work_item." + change.action)
    before = parameters["before"]
    check(type(before) is dict and before.keys() == {"revision", "metadata", "fields", "atomic"}
          and type(before["revision"]) is str and type(before["atomic"]) is bool
          and type(before["metadata"]) is dict and type(before["fields"]) is dict)
    if change.action == "update":
        check(before["fields"].keys() == change.fields.keys() and before["revision"])
        for value in before["fields"].values():
            if value != "":
                safe_text(value)
        check(before["fields"] == change.fields or before["atomic"], "conditional_update_required")
    else:
        check(before["fields"] == {})
