"""Actual process contention and durable state/transition invariants."""

import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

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
    store = RunStore(database, workspace=tmp_path)
    run = prepared(store)
    script = """
import json,sys
from pathlib import Path
from aag.adapters.storage.sqlite import RunStore
from aag.domain.errors import GovernanceError
try:
    database = Path(sys.argv[1])
    store = RunStore(database, workspace=database.parent)
    result = store.advance(sys.argv[2], 0, 'running')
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
    store = RunStore(tmp_path / "state.sqlite3", workspace=tmp_path)
    first, replay = prepared(store), prepared(store)
    assert first["run_id"] == replay["run_id"]
    assert len(store.events(first["run_id"])) == 1


def test_directory_index_never_truncates_or_falls_back_to_path(tmp_path, monkeypatch):
    workspace = tmp_path / "root"
    workspace.mkdir()
    info = SimpleNamespace(st_mode=workspace.stat().st_mode, st_dev=1, st_ino=0)
    original = Path.lstat
    monkeypatch.setattr(Path, "lstat", lambda path: info if path == workspace else original(path))
    database = tmp_path / "state.sqlite3"
    with pytest.raises(GovernanceError) as unavailable:
        RunStore(database, workspace=workspace)
    assert unavailable.value.code == "workspace_identity_unavailable" and not database.exists()
    info.st_ino = 2**127 + 1
    store = RunStore(database, workspace=workspace)
    prepared(store)
    info.st_ino = 1
    with pytest.raises(GovernanceError) as mismatch:
        RunStore(database, workspace=workspace)
    assert mismatch.value.code == "workspace_identity_mismatch"


def test_missing_v4_binding_is_never_recreated(tmp_path):
    store = RunStore(tmp_path / "state.sqlite3", workspace=tmp_path)
    run = prepared(store)
    with closing(sqlite3.connect(store.database)) as conn, conn:
        conn.execute("DELETE FROM workspace_binding")
    with pytest.raises(GovernanceError) as read:
        store.get(run["run_id"])
    assert read.value.code == "workspace_identity_mismatch"
    for adopt in (False, True):
        with pytest.raises(GovernanceError) as caught:
            RunStore(store.database, workspace=tmp_path, bind_legacy=adopt)
        assert caught.value.code == "workspace_identity_mismatch"


@pytest.mark.parametrize("missing_schema", [False, True])
def test_read_connection_closes_even_on_query_failure(tmp_path, monkeypatch, missing_schema):
    store = RunStore(tmp_path / "state.sqlite3", workspace=tmp_path)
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
        conn.execute("PRAGMA user_version = 5")
    with pytest.raises(GovernanceError) as caught:
        RunStore(database, workspace=tmp_path)
    assert caught.value.code == "unsupported_database_version"


def test_unknown_effect_cannot_be_reset_to_ready(tmp_path):
    store = RunStore(tmp_path / "state.sqlite3", workspace=tmp_path)
    run = prepared(store)
    run = store.advance(run["run_id"], 0, "running")
    run = store.advance(run["run_id"], 1, "needs_reconciliation")
    with pytest.raises(GovernanceError) as caught:
        store.advance(run["run_id"], 2, "ready")
    assert caught.value.code == "invalid_lifecycle_transition"
    with pytest.raises(GovernanceError) as caught:
        store.advance(run["run_id"], 2, "succeeded")
    assert caught.value.code == "reconciliation_evidence_required"
