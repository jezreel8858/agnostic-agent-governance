"""Operator fixture and isolated, persistent stdio MCP peer. Never makes network calls."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

TYPES = ("Story", "Epic", "Bug", "Task", "Subtask")
ITEM = {
    "key": "DEMO-1", "issue_type": {"name": "Story"}, "updated": "2026-01-01T12:00:00Z",
    "summary": "Preservar a seleção", "description": "Retomar a lista ao reabrir.",
    "status": {"name": "Open"}, "customfield_10001": {"value": "AC1 Retomar a seleção."},
    "customfield_10002": {"value": "R1 Manter a escolha."}, "comments": [],
    "attachments": [{"id": "8", "filename": "image.png", "size": 23, "content_type": "image/png"}],
    "permissions": ["update", "comment"], "comment_audiences": ["internal"],
    "text_format": "plain", "complete": True,
}
SIGNATURES = {
    "jira_get_issue": ("issue_key", "fields", "comment_limit", "update_history"),
    "jira_get_project_fields": ("project_key",),
    "jira_get_project_issue_types": ("project_key",),
    "jira_get_create_fields": ("project_key", "issue_type_id"),
    "jira_search": ("jql", "fields", "projects_filter", "limit", "start_at", "page_token?"),
    "jira_create_issue": ("project_key", "issue_type", "summary", "description?", "additional_fields?"),
    "jira_update_issue": ("issue_key", "fields", "expected_revision", "return_fields?"),
    "jira_add_comment": ("issue_key", "body", "public"),
}


def provider_config(tmp_path: Path, monkeypatch=None) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = tmp_path / "work-items.toml"
    text = """[jira]
enabled = true
url = "https://demo.invalid"
instance = "demonstration"
projects = ["DEMO"]
item_types = ["Epic", "Story", "Task", "Bug", "Subtask"]
operations = ["read", "search", "create", "update", "comment"]
fields = ["summary", "description", "status", "item_type", "body", "criteria", "requirements",
          "attachments", "dependencies", "children", "comments", "parent"]
[jira.custom_fields]
criteria = "customfield_10001"
requirements = "customfield_10002"
[jira.parents]
Subtask = ["Story", "Task"]
Story = ["Epic"]
[jira.limits]
pages = 2
calls = 5
seconds = 60
"""
    for role in ("reader", "publisher"):
        var = f"AAG_TEST_JIRA_{role.upper()}"
        if monkeypatch is not None:
            monkeypatch.setenv(var, f"fixture-{role}-credential")
        else:
            os.environ[var] = f"fixture-{role}-credential"
        text += f"""
[jira.{role}]
id = "{role}"
command = {json.dumps(sys.executable)}
args = ["-I", {json.dumps(str(Path(__file__).resolve()))}]
server_name = "controlled-jira"
server_version = "1"
username = "{role}@demo.invalid"
token_env = "{var}"
"""
    path.write_text(text, encoding="utf-8")
    Path(tmp_path / "items.json").write_text(json.dumps({"DEMO-1": ITEM}), encoding="utf-8")
    return path


def _tool(name, types):
    fields = SIGNATURES[name]
    value_types = {"public": "boolean", "update_history": "boolean", "comment_limit": "integer",
                   "start_at": "integer", "limit": "integer"}
    names = [key.rstrip("?") for key in fields]
    return types.Tool(name=name, inputSchema={
        "type": "object", "additionalProperties": False,
        "properties": {k: {"type": value_types.get(k, "string")} for k in names},
        "required": [k for k in fields if not k.endswith("?")],
    })


def _answer(name: str, args: dict):
    assert os.environ["JIRA_URL"] == "https://demo.invalid"
    assert os.environ["JIRA_PROJECTS_FILTER"] == "DEMO"
    role = os.environ["JIRA_USERNAME"].split("@")[0]
    assert os.environ["JIRA_API_TOKEN"] == f"fixture-{role}-credential"
    assert os.environ["READ_ONLY_MODE"] == ("true" if role == "reader" else "false")
    with Path("calls.jsonl").open("a", encoding="utf-8") as file:
        file.write(json.dumps([role, name, args]) + "\n")
    if Path("error").exists():
        raise ValueError(Path("error").read_text(encoding="utf-8"))
    store = Path("items.json")
    items = json.loads(store.read_text(encoding="utf-8"))
    if name == "jira_get_project_issue_types":
        return [{"name": v, "id": str(i), "subtask": v == "Subtask"} for i, v in enumerate(TYPES, 1)]
    if name in ("jira_get_project_fields", "jira_get_create_fields"):
        return [{"field_id": k, "required": k == "summary"} for k in
                ("summary", "description", "parent", "customfield_10001", "customfield_10002")]
    if name == "jira_get_issue":
        assert args["update_history"] is False
        return items[args["issue_key"]]
    if name == "jira_search":
        assert args["projects_filter"] == "DEMO"
        offset = args["start_at"]
        return {"issues": list(items.values())[offset:offset+1], "start_at": offset, "total": len(items)}
    assert role == "publisher"
    if name == "jira_create_issue":
        key = f"DEMO-{len(items)+1}"
        item = {**ITEM, "key": key, "issue_type": {"name": args["issue_type"]},
                "summary": args["summary"], "description": args.get("description", "")}
        if "additional_fields" in args:
            item["parent"] = {"key": json.loads(args["additional_fields"])["parent"]}
        items[key] = item
        result = {"issue": item}
    elif name == "jira_update_issue":
        item = items[args["issue_key"]]
        assert item["updated"] == args["expected_revision"]
        item.update(json.loads(args["fields"]))
        item["updated"] = "2026-01-02T12:00:00Z"
        result = {"issue": item}
    else:
        assert name == "jira_add_comment"
        item = items[args["issue_key"]]
        result = {"id": str(len(item["comments"])+1), "public": args["public"], "body": args["body"]}
        item["comments"].append(result)
    store.write_text(json.dumps(items), encoding="utf-8")
    return result


async def _serve():
    from mcp import types
    from mcp.server.lowlevel import Server
    from mcp.server.stdio import stdio_server

    server = Server("controlled-jira", version="1")
    enabled = set(os.environ["ENABLED_TOOLS"].split(","))
    if Path("extra-tool").exists():
        enabled.add("jira_update_issue")

    @server.list_tools()
    async def tools():
        return [_tool(name, types) for name in sorted(enabled)]

    @server.call_tool()
    async def call(name: str, arguments: dict):
        assert name in enabled
        return [types.TextContent(type="text", text=json.dumps(_answer(name, arguments)))]

    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(_serve())
