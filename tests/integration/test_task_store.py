"""Task snapshots, additive migration, atomic approval and persisted associations."""

import copy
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


def task_arguments(task_id="task-1", proposal_revision=1):
    policy = load_default_policy().to_dict()
    changes = [{"path": "file.txt", "before_sha256": None, "content": "approved\n"}]
    proposal = {"schema_version": "1", "task_id": task_id,
                "proposal_revision": proposal_revision, "changes": changes,
                "checks": ["focused"]}
    operations = []
    for role, capability, effect, parameters in (
        ("apply", "workspace.write", "write", {"changes": changes}),
        ("verify", "process.execute", "execute", {"check": "focused", "argv": ["python", "-V"],
                                                  "timeout_seconds": 5, "configuration_digest": "a" * 64}),
    ):
        request = {"schema_version": "1", "request_id": f"{task_id}:{proposal_revision}:{role}",
                   "capability": capability, "effect": effect, "targets": ["file.txt"],
                   "parameters": parameters, "required_controls": []}
        operations.append({"role": role, "request": request,
                           "request_digest": canonical_digest(request), "policy": policy,
                           "policy_digest": canonical_digest(policy), "project_digest": "a" * 64,
                           "host": capabilities().to_dict(), "status": "pending_approval"})
    return {"task_id": task_id, "proposal_revision": proposal_revision,
            "input_digest": canonical_digest({"task": task_id, "revision": proposal_revision}),
            "proposal_digest": canonical_digest(proposal), "proposal": proposal,
            "operations": operations}


@pytest.fixture
def store(tmp_path):
    return RunStore(tmp_path / "runs.sqlite3", workspace=tmp_path)


def approve(store, task):
    return store.approve_task(task["task_id"], task["proposal_revision"], task["revision"],
                              task["proposal_digest"], "maintainer")


def finish_children(store, task, final_state="succeeded"):
    for item in store.task_runs(task["task_id"], task["proposal_revision"]):
        run = item["run"]
        run = store.advance(run["run_id"], run["revision"], "running")
        store.advance(run["run_id"], run["revision"], final_state,
                      result={"schema_version": "1", "outcome": final_state})


def test_migration_from_v1_preserves_run_and_events_then_adds_tasks(tmp_path):
    database = tmp_path / "legacy.sqlite3"
    operation = task_arguments()["operations"][0]
    with sqlite3.connect(database) as conn:
        conn.executescript("""
        CREATE TABLE runs (
          run_id TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE,
          request_digest TEXT NOT NULL, policy_digest TEXT NOT NULL,
          project_digest TEXT NOT NULL, request_json TEXT NOT NULL,
          policy_json TEXT NOT NULL, host_json TEXT NOT NULL,
          status TEXT NOT NULL, revision INTEGER NOT NULL,
          authorization_json TEXT, result_json TEXT,
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE TABLE events (
          event_id INTEGER PRIMARY KEY, run_id TEXT NOT NULL,
          revision INTEGER NOT NULL, kind TEXT NOT NULL,
          payload_json TEXT NOT NULL, created_at TEXT NOT NULL,
          FOREIGN KEY(run_id) REFERENCES runs(run_id), UNIQUE(run_id,revision)
        );
        CREATE UNIQUE INDEX one_running ON runs((1)) WHERE status='running';
        PRAGMA user_version=1;
        """)
        conn.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,NULL,NULL,?,?)", (
            "legacy-run", operation["request"]["request_id"], operation["request_digest"],
            operation["policy_digest"], operation["project_digest"], json.dumps(operation["request"]),
            json.dumps(operation["policy"]), json.dumps(operation["host"]), "pending_approval", 0,
            "2026-12-11T00:00:00+00:00", "2026-12-11T00:00:00+00:00",
        ))
        conn.execute("INSERT INTO events VALUES (NULL,?,0,'prepared',?,?)",
                     ("legacy-run", '{"status":"pending_approval"}', "2026-12-11T00:00:00+00:00"))
        before_run = conn.execute("SELECT * FROM runs").fetchone()
        before_events = conn.execute("SELECT * FROM events").fetchall()
    with pytest.raises(GovernanceError) as caught:
        RunStore(database, workspace=tmp_path)
    assert caught.value.code == "workspace_identity_required"
    migrated = RunStore(database, workspace=tmp_path, bind_legacy=True)
    migrated.prepare_task(**task_arguments("new-task"))
    RunStore(database, workspace=tmp_path)  # Reopening does not repeat migration.
    with sqlite3.connect(database) as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 4
        assert conn.execute("SELECT * FROM runs WHERE run_id='legacy-run'").fetchone() == before_run
        assert conn.execute("SELECT * FROM events WHERE run_id='legacy-run'").fetchall() == before_events
    assert migrated.get("legacy-run")["request"] == operation["request"]
    assert migrated.task_for_run("legacy-run") is None


def test_task_prepare_is_immutable_idempotent_and_associates_fresh_runs(store):
    arguments = task_arguments()
    first = store.prepare_task(**arguments)
    children = store.task_runs("task-1", 1)
    assert first == store.prepare_task(**arguments)
    assert [item["role"] for item in children] == ["apply", "verify"]
    assert [item["position"] for item in children] == [0, 1]
    assert first["revision"] == 0
    assert first["proposal_revision"] == 1
    assert first["approval"] is first["completion"] is None
    for item in children:
        assert store.task_for_run(item["run"]["run_id"]) == {
            "task_id": "task-1", "proposal_revision": 1, "position": item["position"],
            "role": item["role"], "is_current": True,
        }
        assert len(store.events(item["run"]["run_id"])) == 1
    first["proposal"]["checks"].append("not-stored")
    assert store.get_task("task-1", 1)["proposal"]["checks"] == ["focused"]


@pytest.mark.parametrize("owner", ["standalone", "other_task"])
def test_existing_request_id_rolls_back_entire_task_without_adopting_any_run(store, owner):
    existing = task_arguments("existing")
    collision = existing["operations"][1]
    if owner == "standalone":
        store.prepare(**{key: value for key, value in collision.items() if key != "role"})
    else:
        store.prepare_task(**existing)
    requested = task_arguments("new-task")
    requested["operations"][1] = collision
    with pytest.raises(GovernanceError) as caught:
        store.prepare_task(**requested)
    assert caught.value.code == "task_run_conflict"
    with pytest.raises(GovernanceError) as caught:
        store.get_task("new-task", 1)
    assert caught.value.code == "task_not_found"
    with sqlite3.connect(store.database) as conn:
        assert conn.execute("SELECT 1 FROM runs WHERE request_id='new-task:1:apply'").fetchone() is None


def test_standalone_prepare_cannot_reuse_a_task_child(store):
    arguments = task_arguments()
    store.prepare_task(**arguments)
    child = arguments["operations"][0]
    with pytest.raises(GovernanceError) as caught:
        store.prepare(**{key: value for key, value in child.items() if key != "role"})
    assert caught.value.code == "task_run_conflict"


@pytest.mark.parametrize("change", ["proposal", "operations", "input_digest"])
def test_reusing_proposal_identity_with_different_content_is_rejected(store, change):
    arguments = task_arguments()
    store.prepare_task(**arguments)
    changed = copy.deepcopy(arguments)
    if change == "proposal":
        changed["proposal"]["checks"] = ["another"]
        changed["proposal_digest"] = canonical_digest(changed["proposal"])
    elif change == "operations":
        child = changed["operations"][1]
        child["request"]["parameters"]["argv"] = ["python", "--version"]
        child["request_digest"] = canonical_digest(child["request"])
    else:
        changed["input_digest"] = "b" * 64
    with pytest.raises(GovernanceError) as caught:
        store.prepare_task(**changed)
    assert caught.value.code == "idempotency_conflict"


def test_proposal_revisions_are_contiguous_and_supersede_ready_children(store):
    with pytest.raises(GovernanceError) as caught:
        store.prepare_task(**task_arguments(proposal_revision=2))
    assert caught.value.code == "proposal_revision_conflict"
    first = approve(store, store.prepare_task(**task_arguments()))
    second = store.prepare_task(**task_arguments(proposal_revision=2))
    assert second["proposal_revision"] == 2
    assert second["revision"] == 0
    assert second["is_current"] is True
    assert store.get_task("task-1", 1)["is_current"] is False
    old = store.task_runs("task-1", 1)[0]["run"]
    with pytest.raises(GovernanceError) as caught:
        store.advance(old["run_id"], old["revision"], "running")
    assert caught.value.code == "task_superseded"
    with pytest.raises(GovernanceError) as caught:
        approve(store, first)
    assert caught.value.code == "task_superseded"
    with pytest.raises(GovernanceError) as caught:
        store.prepare_task(**task_arguments(proposal_revision=4))
    assert caught.value.code == "proposal_revision_conflict"


@pytest.mark.parametrize("state", ["running", "needs_reconciliation"])
def test_unresolved_child_blocks_new_proposal_until_explicit_resolution(store, state):
    task = approve(store, store.prepare_task(**task_arguments()))
    child = store.task_runs(task["task_id"], task["proposal_revision"])[0]["run"]
    child = store.advance(child["run_id"], child["revision"], "running")
    if state == "needs_reconciliation":
        child = store.advance(child["run_id"], child["revision"], state)
    assert [item["run_id"] for item in store.active_runs()] == [child["run_id"]]
    with pytest.raises(GovernanceError) as caught:
        store.prepare_task(**task_arguments(proposal_revision=2))
    assert caught.value.code == "task_unresolved"
    store.advance(child["run_id"], child["revision"], "failed", evidence={"observed": "stopped"})
    assert store.active_runs() == []
    assert store.prepare_task(**task_arguments(proposal_revision=2))["is_current"] is True


def test_approval_binds_every_request_to_one_operator_and_task_origin(store):
    task = store.prepare_task(**task_arguments())
    with pytest.raises(GovernanceError) as caught:
        store.approve_task("task-1", 1, 0, "b" * 64, "maintainer")
    assert caught.value.code == "approval_digest_mismatch"
    assert all(item["run"]["status"] == "pending_approval" for item in store.task_runs("task-1", 1))
    approved = approve(store, task)
    assert approved["revision"] == 1
    assert approved["proposal_digest"] == task["proposal_digest"]
    for item in store.task_runs("task-1", 1):
        run = item["run"]
        assert run["status"] == "ready"
        assert run["revision"] == 1
        assert run["authorization"]["authorization_id"] == approved["approval"]["authorization_id"]
        assert run["authorization"]["request_digest"] == canonical_digest(run["request"])
        assert run["authorization"]["source"] == "local_operator"
        assert store.events(run["run_id"])[-1]["payload"] == approved["approval"]
    assert approve(store, approved) == approved
    assert store.prepare_task(**task_arguments())["approval"] == approved["approval"]


def test_approval_is_atomic_when_a_child_is_no_longer_pending(store):
    task = store.prepare_task(**task_arguments())
    children = store.task_runs("task-1", 1)
    second = children[1]["run"]
    store.advance(second["run_id"], second["revision"], "ready")
    with pytest.raises(GovernanceError) as caught:
        approve(store, task)
    assert caught.value.code == "invalid_lifecycle_transition"
    first = store.get(children[0]["run"]["run_id"])
    assert first["status"] == "pending_approval"
    assert first["authorization"] is None
    assert len(store.events(first["run_id"])) == 1
    assert store.get_task("task-1", 1)["approval"] is None


def test_concurrent_task_approval_uses_one_database_revision(store):
    task = store.prepare_task(**task_arguments())
    script = """
import json,sys
from pathlib import Path
from aag.adapters.storage.sqlite import RunStore
from aag.domain.errors import GovernanceError
try:
    database = Path(sys.argv[1])
    store = RunStore(database, workspace=database.parent)
    result = store.approve_task('task-1',1,0,sys.argv[2],'operator')
    print(json.dumps({'approval':result['approval']['authorization_id']}))
except GovernanceError as error:
    print(json.dumps({'error':error.code}))
"""
    processes = [subprocess.Popen([sys.executable, "-c", script, str(store.database), task["proposal_digest"]],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                 for _ in range(2)]
    outputs = []
    for process in processes:
        stdout, stderr = process.communicate(timeout=15)
        assert process.returncode == 0, stderr
        outputs.append(json.loads(stdout))
    assert sum("approval" in item for item in outputs) == 1
    assert sum(item.get("error") == "revision_conflict" for item in outputs) == 1
    assert store.get_task("task-1", 1)["revision"] == 1
    assert all(len(store.events(item["run"]["run_id"])) == 2 for item in store.task_runs("task-1", 1))


def test_completion_has_separate_cas_revision_and_cannot_be_replaced(store):
    task = approve(store, store.prepare_task(**task_arguments()))
    completion = {"verified": True, "proposal_digest": task["proposal_digest"]}
    with pytest.raises(GovernanceError) as caught:
        store.record_task_completion("task-1", 1, task["revision"], completion)
    assert caught.value.code == "task_incomplete"
    finish_children(store, task)
    with pytest.raises(GovernanceError) as caught:
        store.record_task_completion("task-1", 1, 0, completion)
    assert caught.value.code == "revision_conflict"
    completed = store.record_task_completion("task-1", 1, task["revision"], completion)
    assert completed["revision"] == 2
    assert completed["proposal_revision"] == 1
    assert completed["completion"] == completion
    assert store.record_task_completion("task-1", 1, 2, completion) == completed
    with pytest.raises(GovernanceError) as caught:
        store.record_task_completion("task-1", 1, 2, {"verified": False})
    assert caught.value.code == "idempotency_conflict"


def test_failed_child_never_gets_aggregate_success_completion(store):
    task = approve(store, store.prepare_task(**task_arguments()))
    finish_children(store, task, "failed")
    with pytest.raises(GovernanceError) as caught:
        store.record_task_completion("task-1", 1, task["revision"], {"verified": True})
    assert caught.value.code == "task_incomplete"
    assert store.get_task("task-1", 1)["completion"] is None
