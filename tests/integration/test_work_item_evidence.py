"""Selective continuity over immutable observations in the real SQLite journal."""
import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from test_jira_adapter import Peer
from test_jira_adapter import settings as settings
from test_work_items import bound as bound
from test_work_items import call

from aag.application.service import GovernanceService
from aag.domain.work_items import TargetState

TARGET = {"project": "DEMO", "key": "DEMO-1"}


def read(service, fields, *criteria):
    return call(service, "read", **TARGET, fields=fields, criteria=list(criteria))


def resume(service):
    return call(service, "resume", **TARGET)


@pytest.mark.parametrize("truncation", ["provider", "local"])
def test_jira_projection_and_sqlite_resume_preserve_field_coverage(bound, settings, tmp_path, truncation):
    service, provider = bound
    peer = Peer(settings)
    provider.policy = settings.policy
    provider.collect = lambda query: peer.read(*query.fields)
    prefix = "abc " * 512
    if truncation == "provider":
        peer.item.update(description=prefix, complete=False, truncated=True,
                         coverage={"summary": "read", "issue_type": "read"})
    else:
        peer.item["description"] = prefix + "old"
    first = read(service, ["description"], "AC1")
    assert first["coverage"] == "partial"
    assert first["items"][0]["coverage"]["description"] == "truncated"
    assert first["items"][0]["description"] == prefix
    read(service, ["item_type", "summary"], "AC2")

    peer.item["updated"] = "2026-01-02T12:00:00Z"
    if truncation == "local":
        peer.item["description"] = prefix + "new"
    again = GovernanceService(service.workspace, tmp_path / "state")
    result = resume(again)
    assert result["items"][0]["item_type"] == "Story"
    assert result["changed_fields"] == []
    assert result["revalidation_criteria"] == result["affected_criteria"] == ["AC1"]
    assert len(peer.calls) == 3
    assert peer.calls[-1][1]["fields"] == "description,issuetype,summary,updated"
    assert prefix + "new" not in str(again.store.get(result["run_id"]))


def test_item_text_does_not_establish_impact_without_a_linked_change(bound):
    service, provider = bound
    fields = ["requirements", "criteria"]
    provider.state = TargetState("1", {"requirements": "keep", "criteria": "AC1 restore"})
    read(service, fields)
    initial = resume(service)
    assert initial["items"][0]["criteria"] == "AC1 restore"
    assert initial["criteria_refs"] == initial["affected_criteria"] == []
    read(service, fields, "AC1")
    stable = resume(service)
    assert stable["criteria_refs"] == ["AC1"]
    assert stable["affected_criteria"] == stable["changed_fields"] == []
    provider.state = TargetState("2", {"requirements": "clear", "criteria": "AC1 restore"})
    changed = resume(service)
    assert changed["changed_fields"] == ["requirements"]
    assert changed["affected_criteria"] == ["AC1"]
    assert not changed["revalidation_criteria"]
    assert not resume(service)["affected_criteria"]


def test_each_resume_advances_independent_associations_after_restart(bound, tmp_path):
    service, provider = bound
    provider.state = TargetState("1", {"description": "A", "summary": "fixed"})
    a = read(service, ["description"], "AC1")
    b = read(service, ["summary"], "AC2")
    rows = [service.store.get(r["run_id"]) for r in (a, b)]
    assert all("criterion_groups" not in row["result"]["verification"] for row in rows)
    assert not b["affected_criteria"]  # A focused read did not observe description.
    observations = []
    for revision, value in (("2", "B"), ("3", "B"), ("4", "C")):
        provider.state = TargetState(revision, {"description": value, "summary": "fixed"})
        service = GovernanceService(service.workspace, tmp_path / "state")
        observations.append(resume(service))
    assert [r["affected_criteria"] for r in observations] == [["AC1"], [], ["AC1"]]
    assert [r["changed_fields"] for r in observations] == [["description"], [], ["description"]]
    assert observations[-1]["criteria_refs"] == ["AC1", "AC2"]
    assert all(service.store.get(row["run_id"]) == row for row in rows)
    assert provider.reads == 5 and not provider.calls
    latest = service.store.get(observations[-1]["run_id"])
    assert latest["request"]["parameters"]["criteria"] == []
    assert latest["result"]["verification"]["criterion_groups"] == [
        {"fields": ["summary"], "criteria": ["AC2"]},
        {"fields": ["description"], "criteria": ["AC1"]},
    ]


def test_overlapping_criteria_follow_each_observed_field(bound):
    service, provider = bound
    provider.state = TargetState("1", {"description": "A", "summary": "one"})
    read(service, ["description"], "AC1", "shared")
    read(service, ["summary"], "AC2", "shared")
    provider.state = TargetState("2", {"description": "B", "summary": "one"})
    first = resume(service)
    provider.state = TargetState("3", {"description": "B", "summary": "two"})
    second = resume(service)
    assert first["affected_criteria"] == ["AC1", "shared"]
    assert second["affected_criteria"] == ["AC2", "shared"]
    assert resume(service)["affected_criteria"] == []


def _observations(provider, monkeypatch):
    values = {"description": "abc " * 512, "summary": "title"}
    markers = {"description": "read", "summary": "read"}

    def collect(query):
        item = {"key": query.key, "updated": provider.state.revision, "coverage": {"updated": "read"}}
        for name in query.fields:
            item["coverage"][name] = markers[name]
            if markers[name] in ("read", "partial", "truncated"):
                item[name] = values[name][:2048]
        complete = all(v in ("read", "empty") for v in item["coverage"].values())
        return {"items": [item], "coverage": "complete" if complete else "partial"}

    monkeypatch.setattr(provider, "collect", collect)
    return values, markers


def test_equal_prefix_new_revision_requires_only_dependent_criteria(bound, monkeypatch):
    service, provider = bound
    values, markers = _observations(provider, monkeypatch)
    markers["description"] = "truncated"
    values["description"] += "old"
    read(service, ["description"], "AC1")
    read(service, ["summary"], "AC2")
    values["description"] = values["description"][:2048] + "new"
    provider.state = replace(provider.state, revision="2")
    result = resume(service)
    assert result["changed_fields"] == []
    assert result["affected_criteria"] == ["AC1"]
    assert result["revalidation_criteria"] == ["AC1"]
    assert result["items"][0]["coverage"]["summary"] == "read"


@pytest.mark.parametrize("marker", ["partial", "omitted", "absent", "truncated", "unavailable"])
def test_coverage_loss_and_recovery_do_not_claim_a_content_change(bound, monkeypatch, marker):
    service, provider = bound
    _, markers = _observations(provider, monkeypatch)
    read(service, ["description"], "AC1")
    read(service, ["summary"], "AC2")
    markers["description"] = marker
    provider.state = replace(provider.state, revision="2")
    lost = resume(service)
    markers["description"] = "read"
    restored = resume(service)
    for observation in (lost, restored):
        assert observation["affected_criteria"] == ["AC1"]
        assert observation["revalidation_criteria"] == ["AC1"]
        assert observation["changed_fields"] == []
    assert not resume(service)["affected_criteria"]


def test_explicit_empty_is_observed_and_can_change(bound, monkeypatch):
    service, provider = bound
    _, markers = _observations(provider, monkeypatch)
    markers["summary"] = "empty"
    read(service, ["summary"], "AC1")
    provider.state = replace(provider.state, revision="2")
    assert not resume(service)["affected_criteria"]
    markers["summary"] = "read"
    result = resume(service)
    assert result["affected_criteria"] == ["AC1"]
    assert result["changed_fields"] == ["summary"]
    assert not result["revalidation_criteria"]


def test_resume_in_another_process_uses_sqlite_associations(bound, tmp_path):
    service, provider = bound
    provider.state = TargetState("1", {"description": "first", "summary": "one"})
    read(service, ["description"], "AC1")
    read(service, ["summary"], "AC2")
    assert not resume(service)["affected_criteria"]
    child = """
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from test_work_items import GovernanceService, Provider, TargetState, call, composition
provider = Provider()
provider.state = TargetState("2", {"description": "second", "summary": "one"})
composition._work_item_provider = lambda *args: provider
GovernanceService._item_mode = lambda self: "publish"
service = GovernanceService(Path(sys.argv[2]), Path(sys.argv[3]))
print(json.dumps(call(service, "resume", project="DEMO", key="DEMO-1")))
"""
    result = subprocess.run(
        [sys.executable, "-c", child, str(Path(__file__).parent),
         str(service.workspace), str(tmp_path / "state")],
        capture_output=True, check=True, timeout=90,
    )
    assert json.loads(result.stdout)["affected_criteria"] == ["AC1"]
    provider.state = TargetState("2", {"description": "second", "summary": "one"})
    assert not resume(service)["affected_criteria"]


def test_group_history_is_bounded_and_can_span_multiple_sets_of_criteria(bound):
    service, provider = bound
    for index in range(20):
        read(service, ["summary"], f"AC{index}", f"other{index}")
    first = resume(service)
    assert len(first["criteria_refs"]) == 40
    read(service, ["summary"], "new")
    provider.state = TargetState("2", {"summary": "changed"})
    last = resume(service)
    groups = service.store.get(last["run_id"])["result"]["verification"]["criterion_groups"]
    assert len(groups) == 20
    expected = (set(first["criteria_refs"]) - {"AC0", "other0"}) | {"new"}
    assert set(last["affected_criteria"]) == expected
    assert not resume(service)["affected_criteria"]
