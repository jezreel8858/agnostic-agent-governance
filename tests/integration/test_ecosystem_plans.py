"""Exact multi-workspace handoff. Routing itself is tested at the composition boundary."""

import pytest
import test_plans
import test_tasks
from test_plans import fact, plan, review

from aag.application.ecosystem_plans import ecosystem_plan_status
from aag.application.service import Ecosystem, GovernanceService, initialize_project
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest

project = test_plans.project
A, B, C = (name + "@" + name * 64 for name in "abc")


def target(ref, key="fix"):
    return {"project_ref": ref, "plan_id": "answer", "task_id": key}


def artifact(projects, **updates):
    return {
        "schema_version": "1", "ecosystem_id": "demo", "plan_id": "shared",
        "plan_revision": 1, "objective": "Coordinate the answer", "projects": projects,
        **updates,
    }


def link(ref, service, local):
    return {"project_ref": ref, **service.register_plan(local)}


@pytest.fixture
def services(project, tmp_path):
    result = {A: project}
    for ref in (B, C):
        workspace = tmp_path / ref[0]
        workspace.mkdir()
        initialize_project(workspace, "same-project-id")
        (workspace / "answer.txt").write_bytes(b"before")
        result[ref] = GovernanceService(workspace, runtime_dir=tmp_path / "runtime")
    return result


def test_review_and_stale_prerequisite_across_local_and_cross_project_links(services, tmp_path):
    a, b, c = services.values()
    first = dict(plan()["tasks"][0], review_required=False)
    second = dict(first, task_id="other", depends_on=["fix"])
    shared = artifact([
        link(C, c, plan()), link(B, b, plan(tasks=[second, first])), link(A, a, plan()),
    ], dependencies=[
        {"task": target(C), "depends_on": target(B, "other")},
        {"task": target(B), "depends_on": target(A)},
    ])
    receipt = a.record_plan(fact())
    status = ecosystem_plan_status("demo", shared, services.__getitem__)
    assert status["plan_digest"] == canonical_digest(shared)
    assert not status["atomic"] and not status["partial"]
    assert status["ready_tasks"] == [target(A)]
    assert status["projects"][2]["tasks"][0]["state"] == "review_pending"
    a.record_plan(review(receipt, verdict="CHANGES_REQUESTED", findings=["Wrong answer"]))
    status = ecosystem_plan_status("demo", shared, services.__getitem__)
    assert status["ready_tasks"] == [target(A)]
    assert status["projects"][2]["tasks"][0]["state"] == "changes_requested"
    a.record_plan(review(receipt, 2))
    assert ecosystem_plan_status("demo", shared, services.__getitem__)["ready_tasks"] == [target(B)]
    b.record_plan(fact())
    b.record_plan(fact(1, task_id="other"))
    reopened = {ref: GovernanceService(s.workspace, tmp_path / "runtime") for ref, s in services.items()}
    resumed = ecosystem_plan_status("demo", shared, reopened.__getitem__)
    assert resumed["ready_tasks"] == [target(C)]
    summary = resumed["projects"][2]["tasks"][0]
    assert summary["review"]["current"] and summary["review"]["independence"] == "unverified"
    assert summary["review"]["origin"] == "other_session"
    assert summary["mode"] == "guided" and "bounded_status" not in summary
    assert summary["observed_check_runs"] == []
    (a.workspace / "answer.txt").write_bytes(b"changed")
    stale = ecosystem_plan_status("demo", shared, reopened.__getitem__)
    assert stale["partial"] and stale["ready_tasks"] == [target(A)]
    front, middle, source = stale["projects"]
    assert source["tasks"][0]["state"] == "stale"
    assert not source["tasks"][0]["review"]["current"]
    assert source["tasks"][0]["review"]["verdict"] == "PASS"
    assert all(t["state"] == "reported" for t in middle["tasks"])
    assert middle["tasks"][0]["blocked_by"] == [target(B)]
    assert middle["tasks"][1]["blocked_by"] == [target(A)]
    assert front["tasks"][0]["blocked_by"] == [target(B, "other")]
    assert stale["plan_digest"] == resumed["plan_digest"]
    assert [p["version"] for p in stale["projects"]] == [0, 2, 3]


@pytest.mark.parametrize("problem", [
    "plan_digest_mismatch", "plan_superseded", "plan_not_found", "project_unavailable",
    "project_ref_changed",
])
def test_partial_observation_blocks_dependent_but_preserves_other_projects(services, monkeypatch, problem):
    a, b, c = services.values()
    source = link(A, a, plan())
    a.record_plan(review(a.record_plan(fact())))
    if problem == "plan_digest_mismatch":
        source["plan_digest"] = "0" * 64
    elif problem == "plan_superseded":
        a.register_plan(plan(plan_revision=2))
    elif problem == "plan_not_found":
        source["plan_revision"] = 2
    shared = artifact([source, link(B, b, plan()), link(C, c, plan())],
                      dependencies=[{"task": target(B), "depends_on": target(A)}])
    monkeypatch.setattr(a._operations, "observe", lambda _: pytest.fail("Unexpected file access"))
    seen = set()

    def resolve(ref):
        if ref == A and (problem == "project_unavailable" or problem == "project_ref_changed" and A in seen):
            raise GovernanceError(problem, "Operator-only details")
        seen.add(ref)
        return services[ref]

    result = ecosystem_plan_status("demo", shared, resolve)
    assert result["partial"] and result["ready_tasks"] == [target(C)]
    assert "Operator-only details" not in str(result)
    unavailable, dependent, _ = result["projects"]
    assert unavailable["unavailable"] == problem and not unavailable["is_current"]
    if problem == "plan_superseded":
        assert not unavailable["tasks"][0]["review"]["current"]
    else:
        assert not unavailable["tasks"]
    assert dependent["tasks"][0]["blocked_by"] == [target(A)]


def test_governed_completion_and_approval_remain_local(project):
    proposal = project.prepare_task(test_tasks.task_payload())
    binding = {k: proposal[k] for k in ("task_id", "proposal_revision", "proposal_digest")}
    scope = ["answer.txt", "dependency.txt", "check.py"]
    task = dict(plan()["tasks"][0], bounded_change=binding, scope=scope, review_required=False)
    shared = artifact([link(A, project, plan(scope=scope, tasks=[task]))])
    pending = ecosystem_plan_status("demo", shared, lambda _: project)
    assert pending["projects"][0]["tasks"][0]["bounded_status"] == "pending_approval"
    assert project.task_status("fix-answer", 1)["approval"] is None
    assert not (project.workspace / "executions.txt").exists()
    project.approve_task("fix-answer", 1, proposal["proposal_digest"])
    done = project.execute_task("fix-answer", 1)
    project.record_plan(fact())
    current = ecosystem_plan_status("demo", shared, lambda _: project)["projects"][0]["tasks"][0]
    assert current["mode"] == "governed" and current["bounded_status"] == "completed"
    assert current["observed_check_runs"] == [done["runs"][1]["run"]["run_id"]]
    (project.workspace / "dependency.txt").write_bytes(b"changed")
    stale = ecosystem_plan_status("demo", shared, lambda _: project)
    assert stale["partial"] and not stale["projects"][0]["tasks"][0]["observed_check_runs"]
    assert (project.workspace / "executions.txt").read_bytes() == b"x"


def test_rebinding_alias_to_identical_plan_requires_new_artifact(services, tmp_path):
    config = tmp_path / "config.toml"
    config.write_text('[ecosystems.demo.projects]\napi = "b"\nweb = "c"\n', encoding="utf-8")
    ecosystem = Ecosystem("demo", tmp_path / "runtime", config)
    api, web = [p["project_ref"] for p in ecosystem.projects()["projects"]]
    shared = artifact([link(api, services[B], plan()), link(web, services[C], plan())],
                      dependencies=[{"task": target(web), "depends_on": target(api)}])
    services[B].record_plan(review(services[B].record_plan(fact())))
    assert ecosystem.plan_status(shared)["ready_tasks"] == [target(web)]
    services[A].register_plan(plan())
    services[A].record_plan(review(services[A].record_plan(fact())))
    config.write_text(f'[ecosystems.demo.projects]\napi = "{services[A].workspace.name}"\nweb = "c"\n',
                      encoding="utf-8")
    restarted = Ecosystem("demo", tmp_path / "runtime", config)
    previous = restarted.plan_status(shared)
    assert previous["partial"] and not previous["ready_tasks"]
    assert previous["projects"][0]["unavailable"] == "invalid_project_ref"
    replacement = restarted.projects()["projects"][0]["project_ref"]
    revised = artifact([link(replacement, services[A], plan()), shared["projects"][1]],
                       dependencies=[{"task": target(web), "depends_on": target(replacement)}],
                       plan_revision=2)
    accepted = restarted.plan_status(revised)
    assert accepted["plan_digest"] != previous["plan_digest"]
    assert accepted["ready_tasks"] == [target(web)]


def test_lost_manifest_does_not_suggest_an_uninitialized_project(services, tmp_path):
    config = tmp_path / "config.toml"
    config.write_text('[ecosystems.demo.projects]\napi = "b"\nweb = "c"\n', encoding="utf-8")
    ecosystem = Ecosystem("demo", tmp_path / "runtime", config)
    api, web = [p["project_ref"] for p in ecosystem.projects()["projects"]]
    shared = artifact([link(api, services[B], plan()), link(web, services[C], plan())])
    (tmp_path / "b" / ".aag" / "project.yaml").rename(tmp_path / "saved.yaml")
    report = ecosystem.plan_status(shared)
    assert report["partial"] and report["ready_tasks"] == [target(web)]
    assert report["projects"][0]["unavailable"] == "project_not_initialized"


@pytest.mark.parametrize("bad", [
    {"schema_version": "2"}, {"ecosystem_id": "other"}, {"plan_revision": 1.0},
    {"objective": " "}, {"approval": True}, {"tasks": []}, {"projects": []},
    {"dependencies": [{"task": target(A), "depends_on": target(B)}] * 257},
])
def test_invalid_artifact_rejected_before_routing(bad):
    item = {"project_ref": A, "plan_id": "answer", "plan_revision": 1, "plan_digest": "1" * 64}
    with pytest.raises(GovernanceError):
        ecosystem_plan_status("demo", {**artifact([item]), **bad}, lambda _: pytest.fail("Routed"))


def test_invalid_references_alias_collisions_and_project_limit_rejected_before_routing():
    item = {"project_ref": A, "plan_id": "answer", "plan_revision": 1, "plan_digest": "1" * 64}
    invalid = [
        {"project_ref": "D:/workspace"}, {"project_ref": A + "\n"}, {"plan_digest": "z" * 64},
        {"plan_revision": 1.0}, {"plan_revision": 0}, {"task_id": "fix"}, {"file": "plan.json"},
    ]
    excessive = [dict(item, project_ref=f"p{i}@" + "1" * 64) for i in range(33)]
    collision = [item, dict(item, project_ref="A@" + "b" * 64)]
    for refs in [excessive, collision] + [[{**item, **bad}] for bad in invalid]:
        with pytest.raises(GovernanceError):
            ecosystem_plan_status("demo", artifact(refs), lambda _: pytest.fail("Routed"))


@pytest.mark.parametrize("task,parent", [
    (target(A), target(A)), (target(B), target(B, "other")), (target(A), target(C)),
    (target(B), target(A)), (target(A), target(B, "unknown")), (target(A), target(B, "other")),
    (target(A), dict(target(B), plan_id="wrong")),
])
def test_reject_bad_links_and_mixed_cycles_before_observation(services, monkeypatch, task, parent):
    a, b, _ = services.values()
    first = plan()["tasks"][0]
    second = dict(first, task_id="other", depends_on=["fix"])
    shared = artifact([link(A, a, plan()), link(B, b, plan(tasks=[first, second]))],
                      dependencies=[{"task": target(B), "depends_on": target(A)},
                                    {"task": task, "depends_on": parent}])
    a.record_plan(fact())
    monkeypatch.setattr(a._operations, "observe", lambda _: pytest.fail("Unexpected file access"))
    with pytest.raises(GovernanceError) as error:
        ecosystem_plan_status("demo", shared, services.__getitem__)
    assert error.value.code == "invalid_plan_dependencies"


def test_total_task_bound_before_observing_any_project(services, monkeypatch):
    a, b, c = services.values()
    first = plan()["tasks"][0]
    large = plan(tasks=[first] + [dict(first, task_id=str(i)) for i in range(63)])
    refs = [link(A, a, large), link(B, b, large)]
    assert len(ecosystem_plan_status("demo", artifact(refs), services.__getitem__)["ready_tasks"]) == 128
    a.record_plan(fact())
    monkeypatch.setattr(a._operations, "observe", lambda _: pytest.fail("Unexpected file access"))
    with pytest.raises(GovernanceError) as error:
        ecosystem_plan_status("demo", artifact([*refs, link(C, c, plan())]), services.__getitem__)
    assert error.value.code == "ecosystem_plan_too_large"
