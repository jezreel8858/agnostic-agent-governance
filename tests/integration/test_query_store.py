"""Durable query checkpoints share revisions, events and the workspace database."""

import json
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest

from aag.adapters.execution.local import capabilities
from aag.adapters.storage.locking import WorkspaceLock
from aag.adapters.storage.sqlite import RunStore
from aag.domain.errors import GovernanceError
from aag.domain.knowledge import KNOWLEDGE_CONTROLS
from aag.domain.models import Authorization, HostCapabilities, OperationRequest
from aag.domain.serialization import canonical_digest
from aag.packs import load_default_policy


@pytest.fixture
def active_query(tmp_path):
    store = RunStore(tmp_path / "runs.sqlite3", workspace=tmp_path)
    return store, start_query(store)


def start_query(store):
    row = ready_query(store, "query-1")
    return store.advance(row["run_id"], row["revision"], "running")


def ready_query(store, request_id):
    request = OperationRequest(
        request_id, "knowledge.query", "external_write", (), {"question": "A bounded question"},
        remote={"connection_id": "configured", "destination_id": "target-1",
                "collection_ref": "collection-1", "source_ids": ["source-1"]},
    ).to_dict()
    policy = load_default_policy().to_dict()
    host = HostCapabilities("reference", "knowledge", "test", "portable",
                            ("knowledge.query",), KNOWLEDGE_CONTROLS).to_dict()
    row = store.prepare(request=request, request_digest=canonical_digest(request), policy=policy,
                        policy_digest=canonical_digest(policy), project_digest="a" * 64,
                        host=host, status="pending_approval")
    auth = Authorization("approval-1", row["request_digest"], "operator", "local_operator")
    return store.advance(row["run_id"], row["revision"], "ready", authorization=auth.to_dict())


def ready_local(store, request_id):
    request = OperationRequest(request_id, "workspace.read", "read", ("file.txt",), {}).to_dict()
    policy = load_default_policy().to_dict()
    return store.prepare(request=request, request_digest=canonical_digest(request), policy=policy,
                         policy_digest=canonical_digest(policy), project_digest="a" * 64,
                         host=capabilities().to_dict(), status="ready")


def progress(query_id="remote-query-1", polls=0):
    return {"schema_version": "1", "outcome": "unknown",
            "verification": {"kind": "remote_query_progress", "query_id": query_id, "polls": polls}}


def test_checkpoint_preserves_state_authority_and_snapshots(active_query):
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
    reopened = RunStore(store.database, workspace=store.workspace)
    assert reopened.get(original["run_id"])["result"] == progress(polls=1)
    with closing(sqlite3.connect(store.database)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 4
        assert conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall() == [
            ("events",), ("plan_bindings",), ("plan_records",), ("plans",),
            ("runs",), ("task_runs",), ("tasks",), ("workspace_binding",),
        ]


def test_callback_commits_before_next_effect_while_owner_holds_workspace_lock(active_query):
    store, row = active_query
    run_id = row["run_id"]
    with ThreadPoolExecutor(max_workers=1) as worker, WorkspaceLock(store.database.with_suffix(".lock")):
        reserved = worker.submit(
            store.checkpoint, run_id, row["revision"],
            result=progress(), evidence={"phase": "send_reserved"},
        ).result(timeout=5)
        observer = RunStore(store.database, workspace=store.workspace)
        assert observer.get(run_id) == reserved
        assert observer.events(run_id)[-1] == {
            "revision": reserved["revision"], "kind": "checkpoint",
            "payload": {"phase": "send_reserved"}, "created_at": reserved["updated_at"],
        }
        finished = store.advance(run_id, reserved["revision"], "succeeded",
                                 result={"schema_version": "1", "outcome": "succeeded"})
        assert finished["revision"] == row["revision"] + 2


def test_event_failure_rolls_back_progress_and_revision(active_query):
    store, row = active_query
    events = store.events(row["run_id"])
    with closing(sqlite3.connect(store.database)) as conn:
        conn.execute("""CREATE TRIGGER fail_event BEFORE INSERT ON events
                        WHEN NEW.kind = 'checkpoint'
                        BEGIN SELECT RAISE(ABORT, 'event unavailable'); END""")
    with pytest.raises(GovernanceError) as caught:
        store.checkpoint(row["run_id"], row["revision"], result=progress(),
                         evidence={"phase": "send_reserved"})
    assert caught.value.code == "storage_conflict"
    assert store.get(row["run_id"]) == row
    assert store.events(row["run_id"]) == events


def test_query_checkpoint_preserves_completed_task_child_authorization_and_events(tmp_path):
    store = RunStore(tmp_path / "runs.sqlite3", workspace=tmp_path)
    proposal = {"task_id": "existing", "proposal_revision": 1, "checks": ["focused"]}
    digest = canonical_digest(proposal)
    policy = load_default_policy().to_dict()
    request = OperationRequest("child", "process.execute", "execute", ("file.txt",),
                               {"check": "focused"}).to_dict()
    store.prepare_task(task_id="existing", proposal_revision=1,
                       input_digest=digest, proposal_digest=digest, proposal=proposal,
                       operations=[{
                           "role": "verify", "request": request,
                           "request_digest": canonical_digest(request), "policy": policy,
                           "policy_digest": canonical_digest(policy), "project_digest": "a" * 64,
                           "host": capabilities().to_dict(), "status": "pending_approval",
                       }])
    approved = store.approve_task("existing", 1, 0, digest, "operator")
    child = store.task_runs("existing", 1)[0]["run"]
    running = store.advance(child["run_id"], child["revision"], "running")
    store.advance(child["run_id"], running["revision"], "succeeded",
                  result={"schema_version": "1", "outcome": "succeeded"})
    completed = store.record_task_completion("existing", 1, approved["revision"], {"verified": True})
    children = store.task_runs("existing", 1)
    events = store.events(child["run_id"])

    query = start_query(store)
    store.checkpoint(query["run_id"], query["revision"], result=progress(),
                     evidence={"phase": "handle_observed"})
    reopened = RunStore(store.database, workspace=store.workspace)
    assert reopened.get_task("existing", 1) == completed
    assert reopened.task_runs("existing", 1) == children
    assert reopened.events(child["run_id"]) == events


def test_uncertain_query_accepts_observation_but_cannot_become_ready_again(active_query):
    store, row = active_query
    row = store.advance(row["run_id"], row["revision"], "needs_reconciliation")
    row = store.checkpoint(row["run_id"], row["revision"], result=progress(),
                           evidence={"phase": "handle_observed"})
    assert row["status"] == "needs_reconciliation"
    with pytest.raises(GovernanceError) as caught:
        store.advance(row["run_id"], row["revision"], "ready", evidence={"retry": True})
    assert caught.value.code == "invalid_lifecycle_transition"


def test_uncertain_remote_effect_only_blocks_new_remote_execution(active_query):
    store, query = active_query
    local, other = ready_local(store, "local"), ready_query(store, "query-2")
    assert store.local_blocker() == query["run_id"]
    with pytest.raises(GovernanceError) as caught:
        store.advance(local["run_id"], local["revision"], "running")
    assert caught.value.code == "workspace_busy"

    uncertain = store.advance(query["run_id"], query["revision"], "needs_reconciliation",
                              result={"schema_version": "1", "outcome": "unknown"})
    history = store.events(query["run_id"])
    reopened = RunStore(store.database, workspace=store.workspace)
    assert reopened.local_blocker() is None
    assert reopened.active_runs() == [uncertain]
    with pytest.raises(GovernanceError) as caught:
        reopened.advance(other["run_id"], other["revision"], "running")
    assert caught.value.code == "workspace_busy"
    assert reopened.get(other["run_id"]) == other

    running = reopened.advance(local["run_id"], local["revision"], "running")
    assert reopened.local_blocker() == local["run_id"]
    assert {row["run_id"] for row in reopened.active_runs()} == {query["run_id"], local["run_id"]}
    reopened.advance(local["run_id"], running["revision"], "succeeded")
    assert reopened.active_runs() == [uncertain]
    assert reopened.events(query["run_id"]) == history


def test_local_uncertainty_still_blocks_every_effect(tmp_path):
    store = RunStore(tmp_path / "runs.sqlite3", workspace=tmp_path)
    local = ready_local(store, "uncertain")
    running = store.advance(local["run_id"], local["revision"], "running")
    uncertain = store.advance(local["run_id"], running["revision"], "needs_reconciliation")
    assert store.local_blocker() == uncertain["run_id"]
    for candidate in (ready_local(store, "other"), ready_query(store, "query")):
        with pytest.raises(GovernanceError) as caught:
            store.advance(candidate["run_id"], candidate["revision"], "running")
        assert caught.value.code == "workspace_busy"
        assert store.get(candidate["run_id"]) == candidate
    assert store.active_runs() == [uncertain]


def test_changed_request_cannot_hide_workspace_uncertainty(active_query):
    store, query = active_query
    uncertain = store.advance(query["run_id"], query["revision"], "needs_reconciliation")
    changed = {**query["request"], "parameters": {"question": "Changed after approval"}}
    with closing(sqlite3.connect(store.database)) as conn, conn:
        conn.execute("UPDATE runs SET request_json=? WHERE run_id=?",
                     (json.dumps(changed), uncertain["run_id"]))
    assert store.local_blocker() == uncertain["run_id"]
    local = ready_local(store, "local")
    with pytest.raises(GovernanceError) as caught:
        store.advance(local["run_id"], local["revision"], "running")
    assert caught.value.code == "workspace_busy"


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
    database = Path(sys.argv[1])
    store = RunStore(database, workspace=database.parent)
    row=store.checkpoint(sys.argv[2],int(sys.argv[3]),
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
