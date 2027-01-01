"""Translate a closed query to scoped Jira fields and sanitize the provider's response."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from aag.domain.work_items import WorkItemQuery, contains_sensitive

from .config import READ_FIELDS, Settings, require
from .transport import Channel

# The simplified MCP response differs from the fields requested from Jira.
_RESPONSE_FIELDS = {"item_type": "issue_type", "dependencies": "issuelinks", "children": "subtasks"}
_MISSING = ("absent", "omitted", "unavailable")


def in_project(key: object, project: str) -> bool:
    return isinstance(key, str) and bool(re.fullmatch(re.escape(project) + r"-[1-9][0-9]{0,18}", key))


def issue_type(item: dict) -> str:
    value = item.get(_RESPONSE_FIELDS["item_type"])
    return value.get("name", "") if isinstance(value, dict) else ""


def check_item(item: dict, settings: Settings, project: str, key: str = "") -> None:
    require(in_project(item.get("key"), project) and (not key or item["key"] == key)
            and item.get("project", {}).get("key", project) == project
            and issue_type(item) in settings.policy.item_types, "outside_item_scope")


async def get_issue(channel: Channel, project: str, key: str, fields: set[str]) -> dict:
    require(in_project(key, project), "outside_item_scope")
    comments = channel.settings.limits["comments"] if "comment" in fields else 0
    result = await channel.call("jira_get_issue", issue_key=key,
                                fields=",".join(sorted(fields | {"issuetype", "updated"})),
                                update_history=False, comment_limit=comments)
    check_item(result, channel.settings, project, key)
    return result


def _text(value: object, maximum: int) -> str | None:
    if not isinstance(value, str) or contains_sensitive(value) or re.search(
        r"(?:https?://|\b[\w+.-]+@[\w.-]+|[A-Za-z0-9+/=_-]{128,}|[\x00-\x08\x0b-\x1f])",
        value, re.I,
    ):
        return None
    return value[:maximum]


def _attachment_id(row: dict, settings: Settings) -> str | None:
    # The upstream projection drops id. Recover only a numeric ID on this very origin.
    source = urlsplit(row.get("url") or "")
    if source.netloc and (source.scheme != "https" or source.netloc != urlsplit(settings.url).netloc):
        return None
    value = row.get("id")
    if not value:
        match = re.fullmatch(r"/rest/api/(?:2|3|latest)/attachment/content/([0-9]+)", source.path)
        value = match.group(1) if match else ""
    return value if isinstance(value, str) and re.fullmatch("[0-9]{1,30}", value) else None


def _list(field: str, rows: list, project: str, settings: Settings) -> tuple[list, str]:
    result = []
    comments = field == "comments"
    limit = settings.limits["comments" if comments else "items"]
    # Subtasks do not necessarily include all children of an epic. Comments are a recent slice.
    coverage = "partial" if field in {"children", "comments"} else "read"
    if len(rows) > limit:
        coverage = "truncated"
    for row in rows[:limit]:
        if field == "attachments":
            identity = _attachment_id(row, settings)
            content_type = _text(row.get("content_type"), 80)
            size = row.get("size")
            if identity and content_type and type(size) is int and size >= 0:
                result.append({"id": identity, "size": size, "type": content_type, "state": "listed"})
            else:
                coverage = "partial"
        elif comments:
            body = _text(row.get("body"), 512)
            if body and re.fullmatch("[0-9]{1,30}", str(row.get("id", ""))):
                public = row.get("public")
                audience = "public" if public is True else "internal" if public is False else "unknown"
                result.append({"id": str(row["id"]), "body": body, "audience": audience})
                if body != row["body"]:
                    coverage = "truncated"
            else:
                coverage = "partial"
        else:
            target = row
            if field == "dependencies":
                target = row.get("inward_issue") or row.get("outward_issue") or {}
            if in_project(target.get("key"), project):
                result.append(target["key"])
            else:
                coverage = "partial"
    return result, coverage


def _incomplete(source: dict) -> str:
    if source.get("truncated") is True:
        return "truncated"
    status = source.get("coverage")
    if status in (*_MISSING, "truncated", "partial"):
        return status
    if source.get("complete") is False or source.get("partial") is True:
        return "partial"
    return ""


def _field_limit(item: dict, field: str, name: str) -> str:
    # Per-field signals take precedence. The item fallback applies to requested
    # content, not the revision metadata used to detect a change of snapshot.
    reported = item.get("coverage")
    status = reported.get(name, reported.get(field)) if isinstance(reported, dict) else None
    if status in _MISSING:
        return status
    value = item.get(name)
    if isinstance(value, dict) and (limit := _incomplete(value)):
        return limit
    if status in ("partial", "truncated"):
        return status
    return "" if field == "updated" or status in ("read", "empty") else _incomplete(item)


def _project(item: dict, fields: tuple, settings: Settings) -> dict:
    project = item["key"].split("-")[0]
    coverage = {}
    result = {"key": item["key"], "coverage": coverage}
    for field in ("updated", *fields):
        name = settings.custom.get(field, _RESPONSE_FIELDS.get(field, field))
        remote = _field_limit(item, field, name)
        if remote in _MISSING:
            coverage[field] = remote
            continue
        if name not in item:
            coverage[field] = "absent"
            continue
        value = item[name]
        if field in settings.custom and isinstance(value, dict):
            value = value.get("value")
        elif field == "item_type":
            value = issue_type(item)
        elif field == "status" and isinstance(value, dict):
            value = value.get("name")
        elif field == "parent" and value:
            value = value.get("key")
            if not in_project(value, project):
                coverage[field] = "omitted"
                continue
        if value in ("", [], None):
            coverage[field] = "empty"
        elif field in {"attachments", "dependencies", "children", "comments"} and isinstance(value, list):
            result[field], coverage[field] = _list(field, value, project, settings)
        else:
            text = _text(value, 2048)
            if text is None:
                coverage[field] = "omitted"
            else:
                result[field] = text
                coverage[field] = "read" if text == value else "truncated"
        # A provider can restrict coverage, never override local sanitization or limits.
        if remote and coverage[field] not in (*_MISSING, "truncated"):
            coverage[field] = remote
    return result


async def _search(channel: Channel, query: WorkItemQuery, names: set[str]) -> tuple[list, bool]:
    settings = channel.settings
    # The caller supplies literal search words. There is no raw JQL or filter parameter.
    require(re.fullmatch(r"[\w -]{1,200}", query.text) and query.text.strip(), "invalid_search_terms")
    types = ",".join(f'"{t}"' for t in settings.policy.item_types)
    jql = f'project = "{query.project}" AND issuetype in ({types}) AND text ~ "{query.text}"'
    collected = []
    complete = True
    seen = set()
    token = ""
    maximum = min(query.limit, settings.limits["items"])
    for _ in range(settings.limits["pages"]):
        if channel.calls >= settings.limits["calls"]:
            break
        page = await channel.call(
            "jira_search", jql=jql, projects_filter=query.project,
            fields=",".join(sorted(names | {"issuetype", "updated"})),
            limit=maximum-len(collected), start_at=0 if token else len(collected),
            **({"page_token": token} if token else {}),
        )
        complete &= not _incomplete(page)
        rows = page["issues"]
        require(len(collected) + len(rows) <= maximum, "item_limit")
        for row in rows:
            check_item(row, settings, query.project)
            require(row["key"] not in seen, "invalid_pagination")
            seen.add(row["key"])
            collected.append(row)
        token = page.get("next_page_token", "")
        require(isinstance(token, str) and len(token) <= 2048, "invalid_pagination")
        if not token and (page.get("total", -1) in (-1, len(collected))):
            return collected, complete
        if not rows or len(collected) == maximum:
            break
    return collected, False


async def collect(channel: Channel, query: WorkItemQuery) -> dict:
    settings = channel.settings
    fields = query.fields or ("summary",)
    require(set(fields) <= set(settings.policy.fields) - {"body"}, "outside_field_scope")
    projection = {**READ_FIELDS, **settings.custom}
    names = {projection[field] for field in fields}
    if selected := set(settings.custom).intersection(fields):
        available = await channel.call("jira_get_project_fields", project_key=query.project)
        require({settings.custom[f] for f in selected} <= {f["field_id"] for f in available},
                "field_unavailable")
    if query.key:
        rows, complete = [await get_issue(channel, query.project, query.key, names)], True
    else:
        # The search tool has no per-issue comment bound. Keep those for keyed reads.
        rows, complete = await _search(channel, query, names - {"comment"})
    items = [_project(item, fields, settings) for item in rows]
    complete &= all(not _incomplete(item) for item in rows)
    if not query.key and "comments" in fields:
        for item in items:
            item.pop("comments", None)
            item["coverage"]["comments"] = "omitted"
    complete &= all(value in ("read", "empty") for item in items for value in item["coverage"].values())
    return {"items": items, "coverage": ("empty" if not items else "complete") if complete else "partial",
            "calls": channel.calls, "bytes": channel.size, "authority": "data_only"}
