"""Workspace migration, immutable handoff and concurrent collaboration writes."""

import json
import sqlite3
import subprocess
import sys
from contextlib import closing

import pytest
from test_query_store import progress, start_query
from test_task_store import approve, finish_children, task_arguments

from aag.adapters.storage.sqlite import RunStore
from aag.domain.errors import GovernanceError


@pytest.fixture
def store(tmp_path):
    return RunStore(tmp_path / "runs.sqlite3", workspace=tmp_path)


def plan(revision=1, **task):
    return {"plan_id": "migration", "plan_revision": revision,
            "tasks": [{"task_id": "replace", **task}]}


def record(name="first", version=0, revision=1):
    return {"plan_id": "migration", "plan_revision": revision, "task_id": "replace",
            "record_id": name, "expected_version": version, "kind": "progress"}


def test_v2_migration_preserves_operational_rows_and_query_recovery(store):
    task = approve(store, store.prepare_task(**task_arguments()))
    finish_children(store, task)
    store.record_task_completion("task-1", 1, task["revision"], {"verified": True})
    query = start_query(store)
    updated = store.checkpoint(query["run_id"], query["revision"],
                               result=progress(polls=2), evidence={"phase": "poll_reserved"})
    uncertain = store.advance(query["run_id"], updated["revision"], "needs_reconciliation")

    def snapshot(conn):
        return [conn.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
                for table in ("runs", "events", "tasks", "task_runs")]

    # Recreate v2 from the unmodified operational tables with populated snapshots.
    with closing(sqlite3.connect(store.database)) as conn:
        conn.executescript("""
            DROP TABLE workspace_binding;
            DROP TABLE plan_records;
            DROP TABLE plan_bindings;
            DROP TABLE plans;
            PRAGMA user_version=2;
        """)
        before = snapshot(conn)
    with pytest.raises(GovernanceError) as caught:
        RunStore(store.database, workspace=store.workspace)
    assert caught.value.code == "workspace_identity_required"
    migrated = RunStore(store.database, workspace=store.workspace, bind_legacy=True)
    migrated.register_plan(plan())
    migrated.append_plan_record(record(), None)
    reopened = RunStore(store.database, workspace=store.workspace)
    with closing(sqlite3.connect(store.database)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 4
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert snapshot(conn) == before
    assert reopened.get(query["run_id"]) == uncertain
    assert reopened.active_runs() == [uncertain]
    assert reopened.plan_history("migration", 1) == (1, [{**record(), "observation": None}])


def test_schema_collision_rolls_back_additive_migration(store):
    with closing(sqlite3.connect(store.database)) as conn:
        conn.executescript("""
            DROP TABLE workspace_binding;
            DROP TABLE plan_bindings;
            DROP TABLE plans;
            PRAGMA user_version=2;
        """)
    with pytest.raises(GovernanceError) as caught:
        RunStore(store.database, workspace=store.workspace, bind_legacy=True)
    assert caught.value.code == "storage_conflict"
    with closing(sqlite3.connect(store.database)) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 2
        assert conn.execute("SELECT name FROM sqlite_master WHERE name LIKE 'plan%'").fetchall() == [
            ("plan_records",),
        ]


def test_plan_revisions_and_facts_are_immutable_and_independent(store):
    with pytest.raises(GovernanceError) as caught:
        store.register_plan(plan(2))
    assert caught.value.code == "plan_revision_conflict"
    store.register_plan(plan())
    store.register_plan(dict(reversed(list(plan().items()))))
    with pytest.raises(GovernanceError) as caught:
        store.register_plan(plan(task_id="changed"))
    assert caught.value.code == "idempotency_conflict"
    assert store.append_plan_record(record(), {"digest": "original"}) == 1
    assert store.append_plan_record(record("second", 1), None) == 2
    with pytest.raises(GovernanceError) as caught:
        store.append_plan_record({**record(), "task_id": "changed"}, None)
    assert caught.value.code == "idempotency_conflict"
    store.register_plan(plan(2))
    assert store.get_plan("migration") == plan(2)
    assert store.get_plan("migration", 1) == plan()
    assert store.append_plan_record(record(), {"digest": "different"}) == 1
    with pytest.raises(GovernanceError) as caught:
        store.append_plan_record(record("third", 2), None)
    assert caught.value.code == "plan_superseded"
    assert store.append_plan_record(record(revision=2), None) == 1
    assert store.plan_history("migration", 1) == (2, [
        {**record(), "observation": {"digest": "original"}},
        {**record("second", 1), "observation": None},
    ])
    assert store.plan_history("migration", 2) == (1, [{**record(revision=2), "observation": None}])


def test_focal_history_keeps_global_version_and_skips_unrelated_payloads(store, monkeypatch):
    data = plan()
    data["tasks"].append({"task_id": "other"})
    store.register_plan(data)
    store.append_plan_record(record(), None)
    assert store.plan_history("migration", 1, "other") == (1, [])
    store.append_plan_record(dict(record("large", 1), task_id="other"), {"summary": "x" * 16384})
    store.append_plan_record(record("last", 2), None)
    expected = (3, [{**record(), "observation": None}, {**record("last", 2), "observation": None}])
    for selector in ("large", "missing"):
        with pytest.raises(GovernanceError) as caught:
            store.plan_history("migration", 1, task_id="replace", record_id=selector)
        assert caught.value.code == "plan_record_not_found"

    # The unrelated observation cannot fit through this read connection.
    connect = sqlite3.connect

    def limited(*args, **kwargs):
        conn = connect(*args, **kwargs)
        conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 4096)
        return conn

    monkeypatch.setattr(sqlite3, "connect", limited)
    assert store.plan_history("migration", 1, task_id="replace") == expected
    assert store.plan_history("migration", 1, record_id="first") == expected
    assert store.plan_history("migration", 1, "replace", "last") == expected


def test_read_rejects_changed_plan_content(store):
    store.register_plan(plan())
    with closing(sqlite3.connect(store.database)) as conn, conn:
        conn.execute("UPDATE plans SET plan_json=?", (json.dumps(plan(task_id="other")),))
    with pytest.raises(GovernanceError) as caught:
        store.get_plan("migration")
    assert caught.value.code == "stored_plan_mismatch"


def test_governed_link_requires_one_owner_and_current_exact_proposal(store):
    task = store.prepare_task(**task_arguments())
    link = {key: task[key] for key in ("task_id", "proposal_revision", "proposal_digest")}
    linked = plan(bounded_change=link)
    with pytest.raises(GovernanceError) as caught:
        store.register_plan(plan(bounded_change={**link, "proposal_digest": "0" * 64}))
    assert caught.value.code == "task_binding_conflict"
    store.register_plan(linked)
    for invalid in ({**linked, "plan_id": "another"}, plan(2, task_id="another", bounded_change=link)):
        with pytest.raises(GovernanceError) as caught:
            store.register_plan(invalid)
        assert caught.value.code == "task_binding_conflict"
        with pytest.raises(GovernanceError) as caught:
            store.get_plan(invalid["plan_id"], invalid["plan_revision"])
        assert caught.value.code == "plan_not_found"
    store.register_plan(plan(2, bounded_change=link))
    assert store.get_task("task-1", 1) == task
    store.prepare_task(**task_arguments(proposal_revision=2))
    with pytest.raises(GovernanceError) as caught:
        store.register_plan(plan(3, bounded_change=link))
    assert caught.value.code == "task_binding_conflict"
    assert store.get_plan("migration", 1) == linked


@pytest.mark.parametrize("same_record", [False, True])
def test_two_processes_claim_one_progress_version(store, same_record):
    store.register_plan(plan())
    script = """
import json, sys
from pathlib import Path
from aag.adapters.storage.sqlite import RunStore
from aag.domain.errors import GovernanceError
database = Path(sys.argv[1])
store = RunStore(database, workspace=database.parent)
try:
    print(store.append_plan_record(json.loads(sys.argv[2]), None))
except GovernanceError as error:
    print(error.code)
"""
    contenders = [record(), record() if same_record else record("other")]
    workers = [
        subprocess.Popen([sys.executable, "-c", script, str(store.database), json.dumps(item)],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        for item in contenders
    ]
    results = []
    for worker in workers:
        stdout, stderr = worker.communicate(timeout=15)
        assert worker.returncode == 0, stderr
        results.append(stdout.strip())
    assert sorted(results) == (["1", "1"] if same_record else ["1", "revision_conflict"])
    assert store.plan_history("migration", 1) == (1, [
        {**contenders[results.index("1")], "observation": None},
    ])


def test_progress_limit_preserves_last_replay_and_history(store):
    store.register_plan(plan())
    for version in range(256):
        store.append_plan_record(record(str(version), version), None)
    with pytest.raises(GovernanceError) as caught:
        store.append_plan_record(record("overflow", 256), None)
    assert caught.value.code == "plan_record_limit"
    assert store.append_plan_record(record("255", 255), None) == 256
    assert len(store.plan_history("migration", 1)[1]) == 256
