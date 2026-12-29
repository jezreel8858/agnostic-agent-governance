"""A controlled stdio server with persistent state and separate private settings."""

import json

import pytest
from jira_fixture import provider_config

from aag.adapters.jira import load_provider
from aag.domain.work_items import WorkItemChange, WorkItemError, WorkItemQuery

pytest.importorskip("mcp")


def calls(tmp_path):
    return [json.loads(line) for line in (tmp_path / "calls.jsonl").read_text().splitlines()]


def test_stdio_projection_and_pagination(tmp_path, monkeypatch):
    provider = load_provider(provider_config(tmp_path, monkeypatch))
    store = tmp_path / "items.json"
    items = json.loads(store.read_text())
    items["DEMO-2"] = {**items["DEMO-1"], "key": "DEMO-2"}
    store.write_text(json.dumps(items))
    result = provider.collect(WorkItemQuery("DEMO", text="seleção", fields=("summary", "criteria")))
    assert [row["key"] for row in result["items"]] == ["DEMO-1", "DEMO-2"]
    assert "description" not in result["items"][0]
    assert result["coverage"] == "complete"
    records = calls(tmp_path)
    assert all(row[0] == "reader" for row in records)
    assert [name for _, name, _ in records] == ["jira_get_project_fields", "jira_search", "jira_search"]
    assert [args["start_at"] for _, _, args in records[1:]] == [0, 1]
    assert all(args["fields"] == "customfield_10001,issuetype,summary,updated"
               and 'project = "DEMO"' in args["jql"] for _, _, args in records[1:])


def test_stdio_individual_creation_and_conditional_update(tmp_path, monkeypatch):
    provider = load_provider(provider_config(tmp_path, monkeypatch))
    create = WorkItemChange("create", "DEMO", item_type="Subtask", parent="DEMO-1",
                            fields={"summary": "Check"})
    before = provider.inspect(create)
    assert all(name.startswith("jira_get_") for _, name, _ in calls(tmp_path))
    receipt = provider.mutate(create, before)
    assert receipt.key == "DEMO-2" and provider.verify(create, receipt)
    update = WorkItemChange("update", "DEMO", key="DEMO-2", fields={"summary": "Checked"})
    before = provider.inspect(update)
    assert before.fields == {"summary": "Check"} and before.atomic
    receipt = provider.mutate(update, before)
    assert provider.verify(update, receipt)
    records = calls(tmp_path)
    assert all(role == "publisher" for role, _, _ in records)
    assert [name for _, name, _ in records if not name.startswith("jira_get_")] == [
        "jira_create_issue", "jira_update_issue",
    ]
    assert records[-2][2]["expected_revision"] == before.revision
    assert all(not row["comment_limit"] and not row["update_history"]
               for _, name, row in records if name == "jira_get_issue")


def test_stdio_fails_closed_on_unexpected_write_tool(tmp_path, monkeypatch):
    provider = load_provider(provider_config(tmp_path, monkeypatch))
    (tmp_path / "extra-tool").touch()
    with pytest.raises(WorkItemError, match="incompatible_tool_set"):
        provider.collect(WorkItemQuery("DEMO", key="DEMO-1"))
    assert not (tmp_path / "calls.jsonl").exists()
