"""Private, operator-owned stdio endpoints. No project or model supplied settings."""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from aag.domain.serialization import canonical_digest
from aag.domain.work_items import WorkItemError, WorkItemPolicy

READ_FIELDS = {
    "summary": "summary", "description": "description", "status": "status",
    "item_type": "issuetype", "parent": "parent", "dependencies": "issuelinks",
    "children": "subtasks", "attachments": "attachment", "comments": "comment",
}
LIMITS = {"calls": (4, 12), "pages": (1, 5), "items": (10, 25), "comments": (3, 20),
          "bytes": (65536, 1048576), "seconds": (30, 120)}
READ = {"read", "search"}
WRITE = {"create", "update", "comment"}
IDENTIFIER = r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}"


def require(condition: object, code: str = "invalid_provider_configuration") -> None:
    if not condition:
        raise WorkItemError(code)


def _strings(values: list, pattern: str = IDENTIFIER) -> tuple[str, ...]:
    require(isinstance(values, list) and values)
    require(all(isinstance(x, str) and re.fullmatch(pattern, x) for x in values))
    require(len(set(values)) == len(values))
    return tuple(values)


@dataclass(frozen=True)
class Endpoint:
    id: str
    command: str
    args: tuple[str, ...]
    server_name: str
    server_version: str
    username: str
    token_env: str
    tools: frozenset[str]


@dataclass(frozen=True)
class Settings:
    policy: WorkItemPolicy
    cwd: Path
    url: str
    reader: Endpoint | None
    publisher: Endpoint | None
    limits: dict[str, int]
    custom: dict[str, str]
    parents: dict[str, tuple[str, ...]]

    def environment(self, endpoint: Endpoint) -> dict[str, str]:
        token = os.environ.get(endpoint.token_env)
        require(token, "provider_credentials_missing")
        if self.reader and self.publisher:
            other = self.publisher if endpoint == self.reader else self.reader
            require(token != os.environ.get(other.token_env), "connections_not_isolated")
        return {
            "JIRA_URL": self.url, "JIRA_USERNAME": endpoint.username, "JIRA_API_TOKEN": token,
            "JIRA_PROJECTS_FILTER": ",".join(self.policy.projects),
            "READ_ONLY_MODE": "true" if endpoint == self.reader else "false",
            "ENABLED_TOOLS": ",".join(sorted(endpoint.tools)),
        }


def _endpoint(data: dict, tools: set[str]) -> Endpoint:
    require(set(data) == {"id", "command", "args", "server_name", "server_version",
                          "username", "token_env"})
    require(all(isinstance(v, str) and v.strip() and "\x00" not in v
                for k, v in data.items() if k != "args"))
    require(re.fullmatch(IDENTIFIER, data["id"]))
    require(re.fullmatch(r"[A-Z_][A-Z0-9_]{0,79}", data["token_env"]))
    require(Path(data["command"]).is_absolute())
    require(isinstance(data["args"], list) and all(isinstance(v, str) for v in data["args"]))
    return Endpoint(**{**data, "args": tuple(data["args"])}, tools=frozenset(tools))


def _parse(path: Path, config: dict) -> Settings:
    require(set(config) <= {"enabled", "instance", "url", "projects", "item_types", "fields",
                            "operations", "reader", "publisher", "custom_fields", "limits", "parents"})
    require(config["enabled"] is True, "provider_disabled")
    require(re.fullmatch(IDENTIFIER, config["instance"]))
    url = urlsplit(config["url"])
    require(url.scheme == "https" and url.hostname and url.username is None and
            not url.query and not url.fragment and not url.password)
    projects = _strings(config["projects"], r"[A-Z][A-Z0-9_]{0,31}")
    types = _strings(config["item_types"], r"[\w -]{1,80}")
    operations = _strings(config["operations"])
    require(set(operations) <= READ | WRITE)
    custom = config.get("custom_fields", {})
    require(isinstance(custom, dict) and set(custom) <= {"criteria", "requirements"})
    require(all(re.fullmatch(r"customfield_[0-9]+", v) for v in custom.values()))
    require(len(custom) == len(set(custom.values())))
    fields = _strings(config["fields"])
    require(set(fields) <= set(READ_FIELDS) | set(custom) | {"body"})
    raw_limits = config.get("limits", {})
    require(set(raw_limits) <= LIMITS.keys())
    limits = {k: raw_limits.get(k, default) for k, (default, _) in LIMITS.items()}
    require(all(type(v) is int and 0 < v <= LIMITS[k][1] for k, v in limits.items()))
    parents = {k: _strings(v, r"[\w -]{1,80}") for k, v in config.get("parents", {}).items()}
    require(all(k in types and set(v) <= set(types) for k, v in parents.items()))

    reader = publisher = None
    if READ.intersection(operations):
        tools = {"jira_get_project_fields"} if custom else set()
        if "read" in operations:
            tools.add("jira_get_issue")
        if "search" in operations:
            tools.add("jira_search")
        reader = _endpoint(config["reader"], tools)
    if WRITE.intersection(operations):
        tools = {"jira_get_issue"}
        if "create" in operations:
            tools.update({"jira_get_project_issue_types", "jira_get_create_fields", "jira_create_issue"})
        if "update" in operations:
            tools.add("jira_update_issue")
        if "comment" in operations:
            tools.add("jira_add_comment")
        publisher = _endpoint(config["publisher"], tools)
    if reader and publisher:
        require(reader.id != publisher.id and reader.username.casefold() != publisher.username.casefold()
                and reader.token_env != publisher.token_env, "connections_not_isolated")
    active = publisher or reader
    require(active is not None)
    policy = WorkItemPolicy(
        instance=config["instance"], connection_id=active.id, projects=projects, item_types=types,
        fields=fields, operations=operations,
        reader_id=reader.id if reader else "",
        fingerprint=canonical_digest({"contract": "jira-stdio-v1", "settings": config,
                                      "limits": limits, "cwd": str(path.parent)}),
    )
    return Settings(policy, path.parent, config["url"], reader, publisher, limits, custom, parents)


def load_settings(path: Path) -> Settings:
    try:
        config = tomllib.loads(path.read_text(encoding="utf-8"))
        require(set(config) == {"jira"})
        return _parse(path.resolve(), config["jira"])
    except WorkItemError:
        raise
    except (KeyError, TypeError, ValueError, OSError, AttributeError):
        raise WorkItemError("invalid_provider_configuration") from None
