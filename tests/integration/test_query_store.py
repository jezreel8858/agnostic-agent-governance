"""Durable query progress uses run revisions and preserves the existing v1 database."""

import json
import sqlite3
import subprocess
import sys

import pytest

from aag.adapters.storage.sqlite import RunStore
from aag.domain.errors import GovernanceError
from aag.domain.knowledge import KNOWLEDGE_CONTROLS
from aag.domain.models import Authorization, HostCapabilities, OperationRequest
from aag.domain.serialization import canonical_digest
from aag.packs import load_default_policy


@pytest.fixture
def active_query(tmp_path):
    store = RunStore(tmp_path / "runs.sqlite3")
    request = OperationRequest(
        "query-1", "knowledge.query", "external_write", (), {"question": "A bounded question"},
        remote={"connection_id": "configured", "notebook_id": "book-1", "source_ids": ["source-1"]},
    ).to_dict()
    policy = load_default_policy().to_dict()
    host = HostCapabilities("reference", "knowledge", "test", "portable",
                            ("knowledge.query",), KNOWLEDGE_CONTROLS).to_dict()
    row = store.prepare(request=request, request_digest=canonical_digest(request), policy=policy,
                        policy_digest=canonical_digest(policy), project_digest="a" * 64,
                        host=host, status="pending_approval")
    auth = Authorization("approval-1", row["request_digest"], "operator", "local_operator")
    row = store.advance(row["run_id"], row["revision"], "ready", authorization=auth.to_dict())
    row = store.advance(row["run_id"], row["revision"], "running")
    return store, row


def progress(query_id="remote-query-1", polls=0):
    return {"schema_version": "1", "outcome": "unknown",
            "verification": {"kind": "remote_query_progress", "query_id": query_id, "polls": polls}}


def test_checkpoint_preserves_state_authority_and_snapshots_and_needs_no_migration(active_query):
    store, original = active_query
    evidence = {"phase": "poll_reserved", "polls": 1, "query_id": "remote-query-1"}
    updated = store.checkpoint(original["run_id"], original["revision"],
                               result=progress(polls=1), evidence=evidence)
    assert updated["revision"] == original["revision"] + 1
    for field in ("status", "request", "request_digest", "policy", "policy_digest", "project_digest",
                  "host", "authorization", "created_at"):
        assert updated[field] == original[field]
    assert updated["result"] == progress(polls=1)
    assert store.events(original["run_id"])[-1]["kind"] == "checkpoint"
    assert store.events(original["run_id"])[-1]["payload"] == evidence
    assert RunStore(store.database).get(original["run_id"])["result"] == progress(polls=1)
    with sqlite3.connect(store.database) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
        assert conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall() == [
            ("events",), ("runs",),
        ]


def test_uncertain_query_accepts_observation_but_cannot_become_ready_again(active_query):
    store, row = active_query
    row = store.advance(row["run_id"], row["revision"], "needs_reconciliation")
    row = store.checkpoint(row["run_id"], row["revision"], result=progress(),
                           evidence={"phase": "handle_observed"})
    assert row["status"] == "needs_reconciliation"
    with pytest.raises(GovernanceError) as caught:
        store.advance(row["run_id"], row["revision"], "ready", evidence={"retry": True})
    assert caught.value.code == "invalid_lifecycle_transition"


@pytest.mark.parametrize("terminal", ["succeeded", "failed"])
def test_checkpoint_never_reopens_a_terminal_result(active_query, terminal):
    store, row = active_query
    row = store.advance(row["run_id"], row["revision"], terminal,
                        result={"schema_version": "1", "outcome": terminal})
    with pytest.raises(GovernanceError) as caught:
        store.checkpoint(row["run_id"], row["revision"], result=progress(), evidence={"phase": "poll_reserved"})
    assert caught.value.code == "invalid_checkpoint_state"
    assert store.get(row["run_id"]) == row


@pytest.mark.parametrize("state", ["pending_approval", "ready"])
def test_checkpoint_cannot_skip_authorization_or_reservation(active_query, state):
    store, active = active_query
    request = {**active["request"], "request_id": "not-started"}
    row = store.prepare(request=request, request_digest=canonical_digest(request), policy=active["policy"],
                        policy_digest=active["policy_digest"], project_digest=active["project_digest"],
                        host=active["host"], status=state)
    with pytest.raises(GovernanceError) as caught:
        store.checkpoint(row["run_id"], row["revision"], result=progress(), evidence={"phase": "send_reserved"})
    assert caught.value.code == "invalid_checkpoint_state"
    assert len(store.events(row["run_id"])) == 1


def test_stale_checkpoint_cannot_reset_handle_or_poll_budget(active_query):
    store, row = active_query
    first = store.checkpoint(row["run_id"], row["revision"], result=progress(polls=1),
                             evidence={"phase": "poll_reserved", "polls": 1})
    with pytest.raises(GovernanceError) as caught:
        store.checkpoint(row["run_id"], row["revision"], result=progress("different", polls=0),
                         evidence={"phase": "send_reserved"})
    assert caught.value.code == "revision_conflict"
    assert store.get(row["run_id"]) == first


@pytest.mark.parametrize("value", [True, -1, 1 << 63])
def test_checkpoint_rejects_unsupported_revisions_with_structured_error(active_query, value):
    store, row = active_query
    with pytest.raises(GovernanceError) as caught:
        store.checkpoint(row["run_id"], value, result=progress(), evidence={})
    assert caught.value.code == "invalid_revision"


def test_non_json_progress_cannot_partially_change_the_run(active_query):
    store, row = active_query
    with pytest.raises(GovernanceError):
        store.checkpoint(row["run_id"], row["revision"], result=progress(), evidence={"value": float("nan")})
    assert store.get(row["run_id"]) == row


def test_real_processes_cannot_reserve_the_same_query_attempt_twice(active_query, tmp_path):
    store, row = active_query
    marker = tmp_path / "dispatches.txt"
    script = """
import json,sys
from pathlib import Path
from aag.adapters.storage.sqlite import RunStore
from aag.domain.errors import GovernanceError
try:
    row=RunStore(Path(sys.argv[1])).checkpoint(sys.argv[2],int(sys.argv[3]),
        result={'schema_version':'1','outcome':'unknown','reason':'send_reserved'},
        evidence={'phase':'send_reserved'})
    with Path(sys.argv[4]).open('a',encoding='utf-8') as output: output.write('reserved\\n')
    print(json.dumps({'revision':row['revision']}))
except GovernanceError as error:
    print(json.dumps({'error':error.code}))
"""
    processes = [subprocess.Popen(
        [sys.executable, "-c", script, str(store.database), row["run_id"], str(row["revision"]), str(marker)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    ) for _ in range(2)]
    outcomes = []
    for process in processes:
        stdout, stderr = process.communicate(timeout=15)
        assert process.returncode == 0, stderr
        outcomes.append(json.loads(stdout))
    assert sum("revision" in outcome for outcome in outcomes) == 1
    assert sum(outcome.get("error") == "revision_conflict" for outcome in outcomes) == 1
    assert marker.read_text(encoding="utf-8") == "reserved\n"
    assert store.get(row["run_id"])["revision"] == row["revision"] + 1
