"""Translate one already scoped item. The service alone owns approval and reservations."""

from __future__ import annotations

import json

from aag.domain.serialization import canonical_digest
from aag.domain.work_items import (
    MutationReceipt,
    TargetState,
    WorkItemChange,
    contains_sensitive,
)

from .config import require
from .reading import get_issue, in_project, issue_type
from .transport import Channel


def _arguments(change: WorkItemChange, revision: str) -> tuple[str, dict]:
    if change.action == "create":
        extra = {"additional_fields": json.dumps({"parent": change.parent})} if change.parent else {}
        return "jira_create_issue", {
            "project_key": change.project, "issue_type": change.item_type, **change.fields, **extra,
        }
    if change.action == "comment":
        return "jira_add_comment", {
            "issue_key": change.key, "body": change.fields["body"], "public": change.audience == "public",
        }
    # The reference tool has no compare-and-set argument. Only compatible endpoints
    # advertising this extension may perform conditional text updates.
    return "jira_update_issue", {
        "issue_key": change.key, "fields": json.dumps(change.fields, ensure_ascii=False),
        "expected_revision": revision, "return_fields": "updated",
    }


async def _creation(channel: Channel, change: WorkItemChange) -> dict:
    types = await channel.call("jira_get_project_issue_types", project_key=change.project)
    selected = [row for row in types if row["name"] == change.item_type]
    require(len(selected) == 1 and selected[0]["id"], "unknown_item_type")
    item_type = selected[0]
    available = await channel.call("jira_get_create_fields", project_key=change.project,
                                   issue_type_id=item_type["id"])
    allowed = {row["field_id"] for row in available}
    required = {row["field_id"] for row in available if row["required"]}
    supplied = set(change.fields) | ({"parent"} if change.parent else set())
    require(supplied <= allowed and required <= supplied | {"project", "issuetype"}
            and (not item_type["subtask"] or change.parent), "missing_required_fields")
    metadata = {"creation": canonical_digest({"type": item_type, "fields": available})}
    if change.parent:
        parent = await get_issue(channel, change.project, change.parent, set())
        require(issue_type(parent) in channel.settings.parents.get(change.item_type, ()),
                "invalid_parent_type")
        metadata["parent"] = canonical_digest({"type": issue_type(parent), "updated": parent["updated"]})
    return metadata


def _plain(item: dict, fields: dict) -> dict:
    require(item.get("text_format") == "plain" and item.get("complete") is True
            and not item.get("truncated") and not item.get("media"), "unsafe_item_format")
    require(all(isinstance(item.get(f), str) and not contains_sensitive(item[f]) for f in fields),
            "incomplete_item_fields")
    return {name: item[name] for name in fields}


async def inspect(channel: Channel, change: WorkItemChange) -> TargetState:
    if change.action == "create":
        metadata = await _creation(channel, change)
        name, args = _arguments(change, "")
        return TargetState(metadata={**metadata, "schema": channel.check(name, args)})

    update = change.action == "update"
    item = await get_issue(channel, change.project, change.key, set(change.fields) if update else set())
    revision = item.get("updated")
    require(isinstance(revision, str) and revision and not contains_sensitive(revision),
            "missing_target_revision")
    metadata = {"item_type": issue_type(item)}
    fields = _plain(item, change.fields) if update else {}
    if update and fields == change.fields:
        return TargetState(revision=revision, fields=fields, metadata=metadata)

    # A plain get_issue response does not prove edit permission, comment audience or
    # fidelity of rich text. Absent explicit server guarantees, stop before mutation.
    require(isinstance(item.get("permissions"), list) and change.action in item["permissions"],
            "permission_unverified")
    if not update:
        require(isinstance(item.get("comment_audiences"), list)
                and change.audience in item["comment_audiences"], "audience_unverified")
    name, args = _arguments(change, revision)
    metadata["schema"] = channel.check(name, args)
    return TargetState(revision=revision, fields=fields, metadata=metadata, atomic=update)


async def mutate(channel: Channel, change: WorkItemChange, state: TargetState) -> MutationReceipt:
    name, arguments = _arguments(change, state.revision)
    require(state.metadata.get("schema") == channel.check(name, arguments), "tool_schema_changed")
    result = await channel.call(name, **arguments)
    if change.action == "comment":
        identity = result.get("id", "")
        require(isinstance(identity, str) and identity.isascii() and identity.isdigit()
                and len(identity) <= 30, "unverified_comment_identity")
        return MutationReceipt(change.key, identity)
    key = result.get("issue", {}).get("key")
    require(in_project(key, change.project) and (not change.key or change.key == key),
            "unverified_item_identity")
    return MutationReceipt(key)


async def verify(channel: Channel, change: WorkItemChange, receipt: MutationReceipt) -> bool:
    require(not change.key or receipt.key == change.key, "unverified_item_identity")
    names = {"comment"} if change.action == "comment" else set(change.fields)
    if change.action == "create":
        names.add("parent")
    item = await get_issue(channel, change.project, receipt.key, names)
    if change.action == "comment":
        rows = [row for row in item.get("comments", ()) if row.get("id") == receipt.comment_id]
        return (len(rows) == 1 and rows[0].get("body") == change.fields["body"]
                and rows[0].get("public") is (change.audience == "public"))
    if change.action == "update":
        return _plain(item, change.fields) == change.fields
    return (issue_type(item) == change.item_type and not item.get("truncated")
            and (item.get("parent") or {}).get("key", "") == change.parent
            and all(item.get(name) == text for name, text in change.fields.items()))
