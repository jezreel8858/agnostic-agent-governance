"""Cross-mode state, independent local effects and synthetic provider recovery."""

import shutil
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import test_consultations
import test_service
import test_tasks
from test_consultations import rejected
from test_plans import fact, plan, review

from aag.adapters.execution import local
from aag.application.service import Ecosystem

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
