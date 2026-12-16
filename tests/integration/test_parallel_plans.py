"""Portable work, isolated authority and advisory Git comparisons."""

import json
import shutil
import subprocess
from dataclasses import replace

import pytest
import test_reviewed_documents
import test_tasks
from test_evolution_continuity import governed
from test_plans import fact, plan

from aag.adapters import worktrees
from aag.application.portability import integration, transfer_plan, work_handoff
from aag.application.service import GovernanceService
from aag.contracts.validation import validate
from aag.domain.errors import GovernanceError
from aag.domain.work import change_lease, claim_identity

project = test_tasks.project
A = "a@" + "a" * 64
B = "b@" + "b" * 64


def refs(index=0, project_ref=A, tree=None):
    return {"work_id": f"work-{index:032x}", "project_ref": project_ref,
            "worktree_ref": f"wt-{index if tree is None else tree:032x}"}


def git(root, *args):
    return subprocess.check_output(
        ["git", "-c", "user.name=Offline", "-c", "user.email=offline@example.org",
         "-c", "core.autocrlf=false", "-c", "commit.gpgSign=false", *args],
        cwd=root, text=True, timeout=30,
    ).strip()


def test_claim_identity_rejects_other_revisions_digests_and_physical_targets():
    tree = {**refs(), "revision": 1, "database": "a" * 64}
    claim = {"task_id": "fix", "session_ref": "owner", "generation": 0, "expected_version": 0}
    proposal = {"task_id": "edit", "proposal_revision": 1, "proposal_digest": "b" * 64}

    def linked(**changes):
        return plan(tasks=[dict(plan()["tasks"][0], bounded_change={**proposal, **changes})])

    identity = claim_identity(tree, claim, linked())
    lease = change_lease({"holder": None, "generation": 0}, "claim", claim, 10, 30, identity=identity)
    assert change_lease(lease, "claim", claim, 11, 30, identity=identity)["expires"] == 40
    for other in (
        claim_identity(tree, claim, dict(linked(), plan_revision=2)),
        claim_identity(tree, claim, dict(linked(), objective="Changed")),
        claim_identity(tree, claim, linked(proposal_revision=2)),
        claim_identity(tree, claim, linked(proposal_digest="c" * 64)),
        claim_identity(dict(tree, database="d" * 64), claim, linked()),
    ):
        with pytest.raises(GovernanceError) as mismatch:
            change_lease(lease, "claim", claim, 11, 30, identity=other)
        assert mismatch.value.code == "checkout_reserved"


@pytest.fixture
def trees(project, tmp_path):
    if not shutil.which("git"):
        pytest.skip("Optional local Git")
    root = project.workspace
    git(root, "init", "-q", "-b", "develop")
    git(root, "add", ".")
    git(root, "commit", "-qm", "base")
    git(root, "update-ref", "refs/remotes/origin/develop", "HEAD")
    services = []
    for name in ("bug", "feat"):
        target = tmp_path / name
        git(root, "worktree", "add", "-qb", name, str(target))
        services.append(GovernanceService(target, tmp_path / "runtime"))
    return services


def binding(service):
    return {**refs(), "head": git(service.workspace, "rev-parse", "HEAD"),
            "branch": git(service.workspace, "branch", "--show-current")}


def contract(kind, payload):
    assert validate(kind, payload) == payload
    for value in (dict(payload, approval=True), dict(payload, schema_version="2")):
        with pytest.raises(GovernanceError):
            validate(kind, value)


def test_same_sha_branch_change_and_restart_revalidate_without_changing_v1(project, trees, tmp_path):
    first, second = trees
    source = project.register_plan(plan())
    project.record_plan(fact())
    results = [transfer_plan(project, target, "answer", 1) for target in trees]
    assert results[0] == transfer_plan(project, first, "answer", 1)
    contract("plan_transfer", results[0])
    for result, target in zip(results, trees, strict=True):
        assert result["source"] == {**source, "project_binding": project.store.evidence_scope()}
        assert result["destination"] == {**source, "project_binding": target.store.evidence_scope()}
        assert target.plan_status("answer")["version"] == 0
    old = binding(first)
    ref = work_handoff(first, old, "answer")
    contract("work_handoff", ref)
    restarted = GovernanceService(first.workspace, tmp_path / "runtime")
    assert work_handoff(restarted, old, "answer", previous=ref)["status"] == "current"
    git(first.workspace, "switch", "-qc", "replacement")
    new = binding(first)
    assert new["head"] == old["head"]
    assert first.plan_status("answer", view="handoff", handoff=ref["handoff"])["status"] == "current"
    assert work_handoff(first, new, "answer", previous=ref)["changes"] == ["branch_changed"]
    git(first.workspace, "commit", "--allow-empty", "-qm", "new head")
    check = work_handoff(first, binding(first), "answer", previous=ref)
    assert check["changes"] == ["branch_changed", "head_changed"]
    for target, current, code in (
        (second, old, "handoff_project_mismatch"),
        (first, dict(old, work_id=refs(1)["work_id"]), "handoff_work_mismatch"),
        (first, dict(old, worktree_ref=refs(1)["worktree_ref"]), "handoff_project_mismatch"),
        (first, dict(old, project_ref=B), "handoff_project_mismatch"),
    ):
        with pytest.raises(GovernanceError) as err:
            work_handoff(target, current, "answer", previous=ref)
        assert err.value.code == code


def test_reobserve_files_documents_and_facts_on_resume(project):
    project.register_plan(plan())
    docs = test_reviewed_documents
    document = docs.accepted(project, docs.memory(content="private"))
    context = {**refs(), "branch": "feat", "head": "a" * 40}
    previous = work_handoff(project, context, "answer", document_refs=[document])
    assert "private" not in json.dumps(previous)
    (project.workspace / "answer.txt").write_text("changed", encoding="utf-8")
    project.documents.decide(document, "withdraw")
    current = work_handoff(project, context, "answer", previous=previous)
    assert current["changes"] == ["observations_changed", "document_changed"]
    assert current["handoff"]["version"] == 0
    project.record_plan(fact())
    assert "facts_changed" in work_handoff(project, context, "answer", previous=current)["changes"]
    project.register_plan(plan(plan_revision=2))
    assert "plan_superseded" in work_handoff(project, context, "answer", previous=current)["changes"]


def test_require_explicit_current_proposal_and_recheck_controls(project, trees):
    first, second = trees
    source_link = governed(project)
    project.approve_task("fix-answer", 1, source_link["proposal_digest"])
    assert project.execute_task("fix-answer", 1)["status"] == "completed"
    project.record_plan(fact())
    prepared = first.prepare_task(test_tasks.task_payload(task_id="local"))
    link = {key: prepared[key] for key in source_link}
    requested = transfer_plan(project, first, "answer", 1)
    assert requested["status"] == "remapping_required"
    assert requested["pending"] == ["fix"] and requested["destination"] is None
    assert first.plan_list()["plans"] == []
    for remap in ({"other": link}, {"fix": source_link}, {"fix": dict(link, proposal_digest="a"*64)}):
        with pytest.raises(GovernanceError):
            transfer_plan(project, first, "answer", 1, remap=remap)
    assert first.plan_list()["plans"] == []
    result = transfer_plan(project, first, "answer", 1, remap={"fix": link})
    assert result["source"]["plan_digest"] != result["destination"]["plan_digest"]
    assert first.task_status("local", 1)["approval"] is None
    assert first.plan_status("answer")["version"] == 0
    assert first.plan_status("answer", view="guidance")["reuse"]["reusable"] is False
    previous = work_handoff(first, binding(first), "answer")
    first.host = replace(first.host, controls=())
    assert "observations_changed" in work_handoff(
        first, binding(first), "answer", previous=previous,
    )["changes"]
    second.prepare_task(test_tasks.task_payload(task_id="local"))
    (second.workspace / "dependency.txt").write_text("drift", encoding="utf-8")
    with pytest.raises(GovernanceError) as err:
        transfer_plan(project, second, "answer", 1, remap={"fix": link})
    assert err.value.code == "task_binding_conflict"


def test_import_checks_entire_destination_scope_and_restart_of_revision_numbers(project, trees):
    first, second = trees
    project.register_plan(plan())
    project.register_plan(plan(plan_revision=2, scope=["answer.txt", "future.txt"]))
    with pytest.raises(GovernanceError):
        transfer_plan(project, first, "answer", 1)
    first_import = transfer_plan(project, first, "answer", 2)
    assert first_import == transfer_plan(project, first, "answer", 2)
    assert first_import["source"]["plan_revision"] == 2
    assert first_import["destination"]["plan_revision"] == 1
    project.register_plan(plan(plan_revision=3, scope=["answer.txt", ".git/config"]))
    with pytest.raises(GovernanceError) as err:
        transfer_plan(project, second, "answer", 3)
    assert err.value.code == "protected_target"
    assert second.plan_list()["plans"] == []


def inspect(targets):
    return integration(targets, validate_checkout=worktrees.validate_checkout,
                       base_commit=worktrees.base_commit, changed_files=worktrees.changed_files,
                       merge_base=worktrees.merge_base)


def test_observed_and_planned_overlap_base_and_shared_resources(project, trees, tmp_path):
    targets = []
    for i, service in enumerate(trees):
        checkout = worktrees.inspect_checkout(service.workspace)
        targets.append({**refs(i), "checkout": checkout, "base": checkout["head"],
                        "scopes": ["planned.txt"], "resources": ["port-3100"]})
        (service.workspace / "answer.txt").write_text(str(i), encoding="utf-8")
        (service.workspace / "Added.java").write_text(str(i), encoding="utf-8")
    git(project.workspace, "commit", "--allow-empty", "-qm", "advance")
    git(project.workspace, "update-ref", "refs/remotes/origin/develop", "HEAD")
    other = tmp_path / "b"
    git(project.workspace, "clone", "-q", "--local", str(project.workspace), str(other))
    b = worktrees.inspect_checkout(other)
    (other / "Added.java").write_text("different project", encoding="utf-8")
    targets.append({**refs(1, B, 2), "checkout": b, "base": b["head"], "dependencies": [A]})
    report = inspect(targets)
    contract("integration_report", report)
    assert [entry["base_changed"] for entry in report["targets"]] == [True, True, False]
    collision, *dependencies = report["risks"]
    assert collision["shared_resources"] == ["port-3100"]
    assert [(v["path"], v["left"], v["right"]) for v in collision["overlaps"]] == [
        ("Added.java", "observed", "observed"), ("answer.txt", "observed", "observed"),
        ("planned.txt", "planned", "planned"),
    ]
    assert len(dependencies) == 2
    assert all(entry["depends_on"] == [A] and not entry["overlaps"] for entry in dependencies)
    assert "potential_conflicts_only" in report["limitations"]
    assert "no_merge" in report["limitations"]
    assert str(tmp_path) not in json.dumps(report)
    git(trees[0].workspace, "switch", "-qc", "unbound")
    report = inspect(targets + [{**refs(3), "error": "project_unavailable"}])
    assert report["targets"][0]["issues"] == ["checkout_branch_changed"]
    assert report["targets"][0]["observed_count"] is None
    assert report["targets"][1]["observed_count"] == 2
    assert report["targets"][-1]["issues"] == ["project_unavailable"]


def test_overlaps_are_bounded_and_base_unavailable_does_not_erase_observations():
    def missing(checkout):
        raise GovernanceError("missing_develop", "Unavailable")

    def comparison(targets):
        return integration(targets, validate_checkout=lambda checkout: checkout,
                           base_commit=missing, merge_base=lambda checkout, base: base,
                           changed_files=lambda *args: [f"src/{i}.java" for i in range(33)])

    targets = [{**refs(i), "checkout": {"repository_id": "same"}, "base": str(i) * 40}
               for i in range(2)]
    report = comparison(targets)
    risk = report["risks"][0]
    assert risk["bases_differ"] and risk["truncated"]
    assert risk["overlap_count"] == 33 and len(risk["overlaps"]) == 32
    assert all(t["issues"] == ["missing_develop"] and t["base_changed"] is None
               for t in report["targets"])
    with pytest.raises(GovernanceError) as err:
        comparison(targets * 2)
    assert err.value.code == "duplicate_worktree"
