"""Cross-mode state, independent local effects and synthetic provider recovery."""

import json
import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Event

import test_consultations
import test_service
import test_tasks
from test_consultations import rejected
from test_ecosystem_plans import artifact, link, target
from test_plans import fact, plan, review

from aag.adapters.execution import local
from aag.application.service import Ecosystem, GovernanceService
from aag.domain.serialization import canonical_digest
from aag.interfaces import cli

project = test_tasks.project
setup = test_consultations.setup


def register_pair(individual, config):
    # Same project_id, files and checks. Only the physical workspace differs.
    root = individual.workspace
    shutil.copytree(root, config.parent / "copy")
    with config.open("a", encoding="utf-8") as stream:
        stream.write(f'\n[ecosystems.demo.projects]\na = "{root.name}"\nb = "copy"\n'
                     f'[ecosystems.second.projects]\nshared = "{root.name}"\n')
    ecosystem = Ecosystem("demo", config.parent / "runtime", config)
    refs = {p["alias"]: p["project_ref"] for p in ecosystem.projects()["projects"]}
    return ecosystem, refs["a"], refs["b"]


def replace_and_restart(project, config, old_ref):
    # Keep the original directory alive so the filesystem cannot reuse its ID.
    original = project.workspace.rename(config.parent / "original")
    shutil.copytree(original, project.workspace)
    restarted = Ecosystem("demo", config.parent / "runtime", config)
    replacement = restarted.projects()["projects"][0]["project_ref"]
    assert replacement != old_ref
    return original, restarted, replacement


def test_identical_replacement_cannot_use_approved_effects_in_either_mode(project, tmp_path):
    config = tmp_path / "config.toml"
    ecosystem, a, b = register_pair(project, config)
    run_id = test_service.approve(ecosystem.service(a))["run_id"]
    before = project.status(run_id)
    test_tasks.approved(project)
    original, restarted, replacement = replace_and_restart(project, config, a)
    with rejected("workspace_identity_mismatch"):
        restarted.service(replacement).execute(run_id)
    with rejected("workspace_identity_mismatch"):
        GovernanceService(project.workspace, tmp_path / "runtime").execute(run_id)
    with rejected("workspace_identity_mismatch"):
        project.execute(run_id)
    with rejected("workspace_identity_mismatch"):
        project.prepare(test_service.request("read", "new-attempt"))
    with rejected("workspace_identity_mismatch"):
        restarted.service(replacement).execute_task("fix-answer", 1)
    assert (project.workspace / "answer.txt").read_bytes() == b"before"
    assert not (project.workspace / "executions.txt").exists()
    other = restarted.service(b)
    assert other.execute(test_service.approve(other)["run_id"])["status"] == "succeeded"

    project.workspace.rename(tmp_path / "replacement")
    original.rename(project.workspace)
    resumed = Ecosystem("demo", tmp_path / "runtime", config).service(a)
    assert resumed.status(run_id) == before
    assert resumed.execute(run_id)["status"] == "succeeded"


def test_v3_state_needs_one_explicit_operator_binding_and_cannot_be_rebound(project, tmp_path, capsys):
    config = tmp_path / "config.toml"
    _, a, _ = register_pair(project, config)
    runtime = tmp_path / "runtime"
    database = project.store.database
    # Reproduce the exact v3 namespace for an existing review, then remove only v4 metadata.
    project._plans.namespace = canonical_digest({
        "workspace_id": database.parent.name, "database": str(database.resolve()),
    })
    receipt = project.register_plan(plan())
    project.record_plan(review(project.record_plan(fact())))
    before = project.plan_status("answer", record_id="fact-1")
    task = test_tasks.approved(project)
    run_id = test_service.approve(project)["run_id"]
    approved = project.status(run_id)
    with closing(sqlite3.connect(database)) as conn:
        conn.executescript("DROP TABLE workspace_binding; PRAGMA user_version=3;")
    original = database.read_bytes()
    args = ["--workspace", str(project.workspace), "--runtime-dir", str(runtime)]
    assert cli.main([*args, "execute", run_id]) == 2
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "workspace_identity_required"
    with rejected("workspace_identity_required"):
        Ecosystem("demo", runtime, config).service(a)
    with project.workspace_lock:
        assert cli.main([*args, "bind-legacy-state"]) == 2
        assert json.loads(capsys.readouterr().err)["error"]["code"] == "workspace_busy"
    assert database.read_bytes() == original
    assert cli.main([*args, "bind-legacy-state"]) == 0
    assert json.loads(capsys.readouterr().out) == {"status": "bound", "legacy_version": 3}
    assert cli.main([*args, "bind-legacy-state"]) == 2
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "workspace_already_bound"
    resumed = Ecosystem("demo", runtime, config).service(a)
    assert resumed.status(run_id) == approved
    assert resumed.task_status("fix-answer", 1)["approval"] == task["approval"]
    assert resumed.register_plan(plan()) == receipt
    assert resumed.plan_status("answer", record_id="fact-1") == before
    assert before["record_current"]
    assert resumed.execute(run_id)["status"] == "succeeded"
    bound = database.read_bytes()
    _, restarted, replacement = replace_and_restart(project, config, a)
    assert cli.main([*args, "bind-legacy-state"]) == 2
    assert json.loads(capsys.readouterr().err)["error"]["code"] == "workspace_identity_mismatch"
    with rejected("workspace_identity_mismatch"):
        restarted.service(replacement)
    assert database.read_bytes() == bound


def test_new_store_after_archiving_does_not_accept_an_old_review_for_identical_files(project, tmp_path):
    config = tmp_path / "config.toml"
    _, a, _ = register_pair(project, config)
    receipt = project.register_plan(plan())
    old = project.record_plan(fact())
    _, restarted, replacement = replace_and_restart(project, config, a)
    project.store.database.parent.rename(tmp_path / "archive")
    fresh = restarted.service(replacement)
    assert fresh.register_plan(plan()) == receipt
    assert fresh.record_plan(fact())["binding_digest"] != old["binding_digest"]
    with rejected("review_binding_mismatch"):
        fresh.record_plan(review(old))


def test_governed_completion_and_review_remain_bound_to_original_directory(project, tmp_path):
    config = tmp_path / "config.toml"
    _, a, b = register_pair(project, config)
    done = test_tasks.completed(project)
    proposal = {k: done[k] for k in ("task_id", "proposal_revision", "proposal_digest")}
    scope = ["answer.txt", "dependency.txt", "check.py"]
    task = dict(plan()["tasks"][0], bounded_change=proposal, scope=scope)
    receipt = project.register_plan(plan(scope=scope, tasks=[task]))
    project.record_plan(review(project.record_plan(fact())))
    assert project.plan_status("answer", record_id="fact-1")["record_current"]

    original, restarted, replacement = replace_and_restart(project, config, a)
    with rejected("workspace_identity_mismatch"):
        restarted.service(replacement).task_status("fix-answer", 1)
    with rejected("workspace_identity_mismatch"):
        GovernanceService(project.workspace, tmp_path / "runtime").plan_status("answer")
    shared = artifact([{"project_ref": replacement, **receipt}, link(b, restarted.service(b), plan())])
    partial = restarted.plan_status(shared)
    assert partial["partial"] and partial["ready_tasks"] == [target(b)]
    assert partial["projects"][0]["unavailable"] == "workspace_identity_mismatch"
    assert not partial["projects"][0]["tasks"]

    project.workspace.rename(tmp_path / "replacement")
    original.rename(project.workspace)
    second = Ecosystem("second", tmp_path / "runtime", config)
    shared = second.service(second.projects()["projects"][0]["project_ref"])
    assert shared.task_status("fix-answer", 1)["completion"] == done["completion"]
    status = shared.plan_status("answer", record_id="fact-1")
    assert status["record_current"] and status["tasks"][0]["bounded_status"] == "completed"
    assert (shared.workspace / "executions.txt").read_text() == "x"


def test_same_proposal_digest_never_transfers_task_authority(project, tmp_path):
    ecosystem, a, b = register_pair(project, tmp_path / "config.toml")
    first = project.prepare_task(test_tasks.task_payload())
    other = ecosystem.service(b)
    with rejected("task_not_found"):
        other.task_status("fix-answer", 1)
    second = other.prepare_task(test_tasks.task_payload())
    assert first["proposal_digest"] == second["proposal_digest"]
    owner = ecosystem.service(a)
    owner.approve_task("fix-answer", 1, first["proposal_digest"])
    with rejected("task_approval_required"):
        other.execute_task("fix-answer", 1)
    pending = other.task_status("fix-answer", 1)
    assert pending["approval"] is None
    assert all(entry["run"]["authorization"] is None for entry in pending["runs"])
    done = project.execute_task("fix-answer", 1)
    assert done["status"] == "completed"
    assert owner.task_status("fix-answer", 1)["completion"] == done["completion"]
    assert (other.workspace / "answer.txt").read_bytes() == b"before"
    assert not (other.workspace / "executions.txt").exists()


def test_another_ecosystem_resumes_the_same_local_review_binding(project, tmp_path):
    config = tmp_path / "config.toml"
    ecosystem, a, b = register_pair(project, config)
    second = Ecosystem("second", tmp_path / "runtime", config)
    shared = second.projects()["projects"][0]["project_ref"]
    assert shared != a
    resumed = second.service(shared)
    assert project.store.database == ecosystem.service(a).store.database == resumed.store.database
    assert project.workspace_lock.path == resumed.workspace_lock.path
    project.register_plan(plan())
    receipt = ecosystem.service(a).record_plan(fact())
    resumed.record_plan(review(receipt))
    assert project.plan_status("answer", record_id="fact-1")["record_current"]
    with rejected("plan_not_found"):
        ecosystem.service(b).plan_status("answer")


def test_busy_owner_blocks_individual_access_but_other_project_can_write(project, tmp_path, monkeypatch):
    ecosystem, a, b = register_pair(project, tmp_path / "config.toml")
    run = test_service.approve(project)
    original = local.execute
    written, release = Event(), Event()
    effects = []

    def interrupted(root, request, temporary):
        effects.append(root)
        result = original(root, request, temporary)
        if root == project.workspace:
            written.set()
            assert release.wait(15)
            raise OSError("Lost observation after writing")
        return result

    monkeypatch.setattr(local, "execute", interrupted)
    with ThreadPoolExecutor(max_workers=1) as pool:
        active = pool.submit(ecosystem.service(a).execute, run["run_id"])
        try:
            assert written.wait(15)
            assert project.status(run["run_id"])["status"] == "running"
            with rejected("workspace_busy"):
                project.reconcile(run["run_id"])
            other = ecosystem.service(b)
            duplicate = other.prepare(test_service.request())
            assert duplicate["request_digest"] == run["request_digest"]
            with rejected("run_not_ready"):
                other.execute(duplicate["run_id"])
            other.approve(duplicate["run_id"], duplicate["request_digest"])
            assert other.execute(duplicate["run_id"])["status"] == "succeeded"
            assert not active.done()
        finally:
            release.set()
        assert active.result()["status"] == "needs_reconciliation"
    with rejected("run_not_found"):
        other.reconcile(run["run_id"])
    with rejected("run_not_ready"):
        ecosystem.service(a).execute(run["run_id"])
    assert project.reconcile(run["run_id"])["status"] == "succeeded"
    assert effects == [project.workspace, other.workspace]


def test_uncertain_consultation_resumes_only_at_origin_without_a_second_send(setup):
    individual, provider = setup["service"], setup["provider"]
    ecosystem, a, b = register_pair(individual, setup["config"])
    owner, other = ecosystem.service(a), ecosystem.service(b)
    run = owner.prepare_consultation(setup["query"])["run"]
    duplicate = other.prepare_consultation(setup["query"])["run"]
    assert run["request_digest"] == duplicate["request_digest"]
    individual.approve(run["run_id"], run["request_digest"])
    with rejected("run_not_ready"):
        other.execute_consultation(duplicate["run_id"])
    assert provider.calls == []
    provider.outcome = "unknown"
    lost = owner.execute_consultation(run["run_id"])["run"]
    assert lost["status"] == "needs_reconciliation"
    with rejected("run_not_found"):
        other.reconcile_consultation(run["run_id"])
    read = other.prepare({**test_service.request("read"), "targets": [".aag/project.yaml"]})
    assert other.execute(read["run_id"])["status"] == "succeeded"
    assert individual.status(run["run_id"])["status"] == "needs_reconciliation"
    provider.outcome = "succeeded"
    resumed = individual.reconcile_consultation(run["run_id"])["run"]
    assert resumed["status"] == "succeeded"
    assert resumed["authorization"] == lost["authorization"]
    sent, observed = provider.calls
    assert sent["progress"] is None
    assert observed["progress"]["handle"] == "query-fixture"
    assert observed["progress"]["call_count"] == 1
