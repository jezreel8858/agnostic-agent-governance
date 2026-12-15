"""Actual process contention and durable state/transition invariants."""

import json
import sqlite3
import subprocess
import sys

import pytest

from aag.adapters.execution.local import capabilities
from aag.adapters.storage.sqlite import RunStore
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest
from aag.packs import load_default_policy


def prepared(store):
    request = {"schema_version": "1", "request_id": "same-command", "capability": "workspace.read",
               "effect": "read", "targets": ["file.txt"], "parameters": {}, "required_controls": []}
    policy = load_default_policy().to_dict()
    return store.prepare(request=request, request_digest=canonical_digest(request), policy=policy,
                         policy_digest=canonical_digest(policy), project_digest="a" * 64,
                         host=capabilities().to_dict(), status="ready")


def test_two_processes_cannot_claim_the_same_revision(tmp_path):
    database = tmp_path / "state.sqlite3"
    store = RunStore(database)
    run = prepared(store)
    script = """
import json,sys
from pathlib import Path
from aag.adapters.storage.sqlite import RunStore
from aag.domain.errors import GovernanceError
try:
    result = RunStore(Path(sys.argv[1])).advance(sys.argv[2], 0, 'running')
    print(json.dumps({'status':result['status']}))
except GovernanceError as exc:
    print(json.dumps({'error':exc.code}))
"""
    commands = [subprocess.Popen([sys.executable, "-c", script, str(database), run["run_id"]],
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                for _ in range(2)]
    results = []
    for command in commands:
        stdout, stderr = command.communicate(timeout=15)
        assert command.returncode == 0, stderr
        results.append(json.loads(stdout))
    assert sum(item.get("status") == "running" for item in results) == 1
    assert sum(item.get("error") == "revision_conflict" for item in results) == 1
    assert store.get(run["run_id"])["revision"] == 1
    assert len(store.events(run["run_id"])) == 2


def test_prepare_replay_preserves_state_and_single_event(tmp_path):
    store = RunStore(tmp_path / "state.sqlite3")
    first, replay = prepared(store), prepared(store)
    assert first["run_id"] == replay["run_id"]
    assert len(store.events(first["run_id"])) == 1


@pytest.mark.parametrize("missing_schema", [False, True])
def test_read_connection_closes_even_on_query_failure(tmp_path, monkeypatch, missing_schema):
    store = RunStore(tmp_path / "state.sqlite3")
    conn = sqlite3.connect(":memory:" if missing_schema else store.database)
    monkeypatch.setattr(sqlite3, "connect", lambda *args, **kwargs: conn)
    if missing_schema:
        with pytest.raises(GovernanceError) as caught:
            store.active_runs()
        assert caught.value.code == "storage_unavailable"
        assert isinstance(caught.value.__cause__, sqlite3.OperationalError)
    else:
        assert store.active_runs() == []
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")


def test_database_newer_than_supported_is_not_reinitialized(tmp_path):
    database = tmp_path / "future.sqlite3"
    with sqlite3.connect(database) as conn:
        conn.execute("PRAGMA user_version = 4")
    with pytest.raises(GovernanceError) as caught:
        RunStore(database)
    assert caught.value.code == "unsupported_database_version"


def test_unknown_effect_cannot_be_reset_to_ready(tmp_path):
    store = RunStore(tmp_path / "state.sqlite3")
    run = prepared(store)
    run = store.advance(run["run_id"], 0, "running")
    run = store.advance(run["run_id"], 1, "needs_reconciliation")
    with pytest.raises(GovernanceError) as caught:
        store.advance(run["run_id"], 2, "ready")
    assert caught.value.code == "invalid_lifecycle_transition"
    with pytest.raises(GovernanceError) as caught:
        store.advance(run["run_id"], 2, "succeeded")
    assert caught.value.code == "reconciliation_evidence_required"
