"""Cross-session handoff, review provenance and the existing bounded-change authority."""

from __future__ import annotations

import shutil
from dataclasses import replace

import pytest
import test_query_store
import test_tasks

from aag.application.service import GovernanceService
from aag.domain.errors import GovernanceError
from aag.domain.serialization import canonical_digest

project = test_tasks.project


def plan(**updates):
    shared = {"scope": ["answer.txt"], "objective": "Correct the answer",
              "validation": ["Check the result"], "acceptance_criteria": ["Answer is exact"]}
    return {
        "schema_version": "1", "plan_id": "answer", "plan_revision": 1,
        "baseline": {"repository": "demo", "revision": "base"}, "decisions": ["Keep the API"],
        "tasks": [{"task_id": "fix", **shared, "review_required": True}], **shared, **updates,
    }


def fact(version=0, kind="implementation", **updates):
    return {
        "schema_version": "1", "plan_id": "answer", "plan_revision": 1, "task_id": "fix",
        "record_id": f"fact-{version}", "expected_version": version,
        "kind": kind, "summary": "Test report from editor", **updates,
    }


def review(receipt, version=1, **updates):
    fields = {
        "implementation_id": receipt["record_id"], "binding_digest": receipt["binding_digest"],
        "origin": "other_session", "limitations": ["Authorship not attested"],
        "findings": [], "verdict": "PASS", "declared_tests": ["Pass reported by implementer"],
    }
    return fact(version, "review", **{**fields, **updates})


@pytest.mark.parametrize("bad", [
    {"tasks": []}, {"plan_revision": 1.0}, {"plan_revision": 2**31}, {"plan_id": "other\n"},
    {"scope": ["../answer.txt"]}, {"scope": ["C:/secret"]}, {"scope": ["x", "X"]},
    {"scope": ["other.txt"]}, {"scope": ["a"] * 129}, {"scope": ["folder\\file"]},
    {"validation": []}, {"objective": " "}, {"decisions": [["nested"]]},
    {"approval": True}, {"command": ["write"]}, {"baseline": {"revision": "abc"}},
    {"risks": ["a" * 2049]}, {"tasks": plan()["tasks"] * 2},
    {"tasks": [{**plan()["tasks"][0], "depends_on": ["missing"]}]},
    {"tasks": [{**plan()["tasks"][0], "depends_on": ["next"]},
               {**plan()["tasks"][0], "task_id": "next", "depends_on": ["fix"]}]},
])
def test_invalid_plan_never_registers(project, bad):
    with pytest.raises(GovernanceError):
        project.register_plan(plan(**bad))
    with pytest.raises(GovernanceError, match="answer"):
        project.plan_status("answer")


def test_revision_digest_size_and_portable_projection(project):
    data = plan(objective="Fix ![tracking](https://example.org)", risks=["missed case"])
    receipt = project.register_plan(data)
    assert receipt == project.register_plan(dict(reversed(data.items())))
    assert receipt["plan_digest"] == canonical_digest(data)
    assert project.plan_status("answer", export="json") == data
    markdown = project.plan_status("answer", export="markdown")["markdown"]
    assert "missed case" in markdown and receipt["plan_digest"] in markdown
    assert "![tracking]" not in markdown
    with pytest.raises(GovernanceError):
        project.register_plan(plan())
    with pytest.raises(GovernanceError):
        project.register_plan(plan(plan_revision=3))
    with pytest.raises(GovernanceError):
        project.plan_status("answer", task_id="fix", export="json")
    with pytest.raises(GovernanceError):
        project.plan_status("answer", 2**80)
    with pytest.raises(GovernanceError) as oversize:
        project.register_plan(plan(risks=["ç" * 2048] * 32, assumptions=["ç" * 2048] * 32))
    assert oversize.value.code == "request_too_large"
    with pytest.raises(GovernanceError) as oversized_record:
        project.record_plan(fact(declared_tests=["x" * 2048] * 9))
    assert oversized_record.value.code == "request_too_large"


@pytest.mark.parametrize("bad", [
    {"task_id": "unlisted"}, {"plan_id": "other"}, {"plan_revision": 1.0},
    {"plan_revision": 2}, {"kind": "approve"}, {"expected_version": True},
    {"expected_version": 0.0}, {"scope": ["elsewhere"]}, {"independent": True},
    {"command": "whoami"}, {"observed_check_runs": ["forged"]}, {"verdict": "PASS"},
    {"observation": {"manifest": {}}}, {"binding_digest": "a" * 64}, {"pending": ["progress only"]},
])
def test_facts_cannot_expand_scope_or_supply_observations(project, bad):
    project.register_plan(plan())
    with pytest.raises(GovernanceError):
        project.record_plan(fact(**bad))
    assert project.plan_status("answer")["version"] == 0


def test_continuation_preserves_reviews_and_rejects_reuse_after_change(project):
    project.register_plan(plan())
    implementation = project.record_plan(fact(git_revision="b" * 40, declared_tests=["1 passed"]))
    assert project.plan_status("answer")["tasks"][0]["state"] == "review_pending"
    reviewer = GovernanceService(project.workspace, runtime_dir=project.workspace.parent / "runtime")
    report = reviewer.plan_status("answer", record_id=implementation["record_id"])
    assert report["git_revision_source"] == "declared"
    assert report["tasks"][0]["observed_check_runs"] == []
    manifest = report["record"]["observation"]["manifest"]
    assert [item["path"] for item in manifest["files"]] == ["answer.txt"]
    assert "content" not in manifest["files"][0]
    with pytest.raises(GovernanceError):
        reviewer.record_plan(review(implementation, verdict="CHANGES_REQUESTED"))
    change = review(implementation, verdict="CHANGES_REQUESTED", findings=["Wrong value"])
    reviewer.record_plan(change)
    assert project.plan_status("answer")["tasks"][0]["state"] == "changes_requested"
    source = project.workspace / "answer.txt"
    source.write_text("after", encoding="utf-8")
    with pytest.raises(GovernanceError) as stale:
        reviewer.record_plan(review(implementation, 2))
    assert stale.value.code == "stale_implementation"
    updated = project.record_plan(fact(2, summary="Fixed the wrong value"))
    assert project.plan_status("answer")["tasks"][0]["review"]["current"] is False
    with pytest.raises(GovernanceError):
        reviewer.record_plan(review(implementation, 3))
    verdict = review(updated, 3, origin="self_review")
    receipt = reviewer.record_plan(verdict)
    now = project.plan_status("answer")
    assert now["next_task_id"] is None
    assert now["tasks"][0]["review"] == {
        "record_id": "fact-3", "verdict": "PASS", "current": True, "favorable": True,
        "origin": "self_review", "independence": "unverified",
    }
    source.write_text("another change", encoding="utf-8")
    assert reviewer.record_plan(verdict) == receipt  # replay must not refresh the observation
    now = project.plan_status("answer")
    assert now["version"] == 4 and now["next_task_id"] == "fix"
    assert not now["tasks"][0]["review"]["current"]
    assert not now["tasks"][0]["implementation_current"]
    old = project.plan_status("answer", record_id="fact-1")
    assert not old["record_current"] and old["record"]["findings"] == ["Wrong value"]
    assert project.plan_status("answer", task_id="fix")["record_ids"] == [f"fact-{i}" for i in range(4)]


def test_references_are_scoped_even_for_identical_files_and_reused_ids(project):
    first = plan()["tasks"][0]
    second = dict(first, task_id="other")
    project.register_plan(plan(tasks=[first, second]))
    original = project.record_plan(fact())
    other = project.record_plan(fact(1, task_id="other"))
    with pytest.raises(GovernanceError):
        project.plan_status("answer", task_id="other", record_id="fact-0")
    with pytest.raises(GovernanceError):
        project.record_plan(review(original, 2, task_id="other"))
    with pytest.raises(GovernanceError):
        project.record_plan(review(other, 2, task_id="other", binding_digest=original["binding_digest"]))
    project.record_plan(review(original, 2))
    project.register_plan(plan(plan_revision=2))
    project.register_plan(plan(plan_id="unrelated"))
    assert not project.plan_status("answer", 1, record_id="fact-2")["record_current"]
    assert project.plan_status("answer", 1)["next_task_id"] is None
    with pytest.raises(GovernanceError):
        project.record_plan(fact(3))
    for identity in ({"plan_revision": 2}, {"plan_id": "unrelated"}):
        new = project.record_plan(fact(**identity))
        assert new["binding_digest"] != original["binding_digest"]
        with pytest.raises(GovernanceError):
            project.record_plan(review(original, **identity))


@pytest.mark.parametrize("separate", ["workspace", "runtime"])
def test_identical_plans_and_bytes_do_not_share_review_bindings(project, tmp_path, separate):
    workspace, runtime = project.workspace, tmp_path / "runtime"
    if separate == "workspace":
        workspace = shutil.copytree(workspace, tmp_path / "clone")
    else:
        runtime = tmp_path / "another-runtime"
    other = GovernanceService(workspace, runtime_dir=runtime)
    assert project.register_plan(plan()) == other.register_plan(plan())
    portable = project.plan_status("answer", export="json")
    assert other.plan_status("answer", export="json") == portable == plan()
    original = project.record_plan(fact())
    local = other.record_plan(fact())
    assert original["position"] == local["position"] == 1
    assert original["plan_digest"] == local["plan_digest"] == canonical_digest(plan())
    observation = other.plan_status("answer", record_id="fact-0")["record"]["observation"]
    original_record = project.plan_status("answer", record_id="fact-0")["record"]
    assert observation["manifest"] == original_record["observation"]["manifest"]
    assert original["binding_digest"] != local["binding_digest"]
    with pytest.raises(GovernanceError) as mismatch:
        other.record_plan(review(original))
    assert mismatch.value.code == "review_binding_mismatch"

    resumed = GovernanceService(workspace, runtime_dir=runtime)
    assert resumed.record_plan(review(local))["position"] == 2
    assert other.plan_status("answer")["tasks"][0]["review"]["current"]
    (workspace / "answer.txt").write_bytes(b"later")
    assert resumed.record_plan(fact()) == local
    status = resumed.plan_status("answer", record_id="fact-0")
    assert not status["record_current"] and status["record"]["observation"] == observation


def test_unscoped_experimental_binding_remains_history_until_a_new_implementation(project):
    reference = project.register_plan(plan())
    receipt = {**reference, "record_id": "fact-0", "task_id": "fix"}
    manifest = project._operations.observe(["answer.txt"])
    old = canonical_digest({**receipt, "manifest_digest": canonical_digest(manifest)})
    receipt.update(binding_digest=old, position=1)
    project.store.append_plan_record(fact(), {
        "manifest": manifest, "binding_digest": old, "observed_check_runs": [],
    })
    project.store.append_plan_record(review(receipt), {"binding_digest": old, "independence": "unverified"})
    assert project.record_plan(fact()) == receipt
    assert project.record_plan(review(receipt))["position"] == 2
    history = project.plan_status("answer", record_id="fact-1")
    assert history["record"]["binding_digest"] == old and not history["record_current"]
    summary = history["tasks"][0]
    assert summary["state"] == "stale" and not summary["implementation_current"]
    assert summary["unavailable"] == "review_binding_mismatch"
    with pytest.raises(GovernanceError) as mismatch:
        project.record_plan(review(receipt, 2))
    assert mismatch.value.code == "review_binding_mismatch"
    fresh = project.record_plan(fact(2))
    assert project.plan_status("answer")["tasks"][0]["state"] == "review_pending"
    project.record_plan(review(fresh, 3))
    assert project.plan_status("answer")["tasks"][0]["review"]["current"]
    assert not project.plan_status("answer", record_id="fact-1")["record_current"]


def test_two_separate_receipts_cannot_replace_a_joint_review(project):
    files = ["answer.txt", "dependency.txt"]
    (project.workspace / files[1]).write_text("v1", encoding="utf-8")
    first = plan()["tasks"][0]
    second = dict(first, task_id="other", scope=files[1:])
    joint = dict(first, task_id="pair", scope=files)
    project.register_plan(plan(tasks=[first, second, joint], scope=files))
    left = project.record_plan(fact())
    right = project.record_plan(fact(1, task_id="other"))
    for receipt in (left, right):
        with pytest.raises(GovernanceError) as invalid:
            project.record_plan(review(receipt, 2, task_id="pair"))
        assert invalid.value.code == "review_binding_mismatch"
    both = project.record_plan(fact(2, task_id="pair"))
    project.record_plan(review(both, 3, task_id="pair"))
    assert project.plan_status("answer", 1, record_id="fact-3")["record_current"]
    (project.workspace / files[1]).write_text("v2", encoding="utf-8")
    assert not project.plan_status("answer", 1, record_id="fact-3")["record_current"]
    fresh = project.record_plan(fact(4, task_id="pair"))
    project.record_plan(review(fresh, 5, task_id="pair"))
    reopened = GovernanceService(project.workspace, runtime_dir=project.workspace.parent / "runtime")
    current = reopened.plan_status("answer", 1, record_id="fact-5")
    assert current["record_current"] and current["record"]["binding_digest"] == fresh["binding_digest"]
    assert current["record"]["implementation_id"] == "fact-4"
    assert not reopened.plan_status("answer", 1, record_id="fact-3")["record_current"]


def test_dependencies_progress_and_focal_retrieval(project, monkeypatch):
    first = dict(plan()["tasks"][0], review_required=False)
    second = dict(first, task_id="other", scope=["dependency.txt"], depends_on=["fix"])
    project.register_plan(plan(tasks=[second, first], scope=["dependency.txt", "answer.txt"]))
    assert project.plan_status("answer")["next_task_id"] == "fix"
    project.record_plan(fact(0, "progress", pending=["check inputs"]))
    assert project.plan_status("answer")["tasks"][1]["state"] == "pending"
    assert project.plan_status("answer", record_id="fact-0")["record_current"]
    project.record_plan(fact(1))
    assert not project.plan_status("answer", record_id="fact-0")["record_current"]
    assert project.plan_status("answer")["next_task_id"] == "other"
    project.record_plan(fact(2, task_id="other"))
    assert project.plan_status("answer")["next_task_id"] is None
    (project.workspace / "answer.txt").unlink()
    assert project.plan_status("answer")["next_task_id"] == "fix"
    observed = []
    original = project._operations.observe

    def spy(paths):
        observed.extend(paths)
        return original(paths)

    monkeypatch.setattr(project._operations, "observe", spy)
    assert project.plan_status("answer", task_id="other")["tasks"][0]["implementation_current"]
    assert observed == ["dependency.txt"]


def test_read_controls_protected_files_and_lost_capability(project):
    project.register_plan(plan())
    project.record_plan(fact())
    project.host = replace(project.host, controls=())
    with pytest.raises(GovernanceError):
        project.record_plan(fact(1))
    assert not project.plan_status("answer")["tasks"][0]["implementation_current"]
    scope = [".AAG/project.yaml"]
    project.register_plan(plan(plan_revision=2, scope=scope, tasks=[dict(plan()["tasks"][0], scope=scope)]))
    with pytest.raises(GovernanceError) as protected:
        project.record_plan(fact(plan_revision=2))
    assert protected.value.code == "protected_target"


def test_guided_observation_never_treats_pending_read_as_authorized(project, monkeypatch):
    project.register_plan(plan())
    operations = project._operations
    context = operations.context()
    policy = replace(context.policy, approval_effects=(*context.policy.approval_effects, "read"))
    monkeypatch.setattr(operations, "context", lambda: replace(context, policy=policy))
    monkeypatch.setattr(operations, "observe", lambda paths: pytest.fail("Unauthorized observation"))
    with pytest.raises(GovernanceError) as denied:
        project.record_plan(fact())
    assert denied.value.code == "operation_denied"
    assert project.plan_status("answer")["version"] == 0


def test_review_waits_for_unresolved_local_effects_only(project):
    project.register_plan(plan())
    implementation = project.record_plan(fact())
    store = project.store
    remote = test_query_store.start_query(store)
    with pytest.raises(GovernanceError) as running:
        project.record_plan(review(implementation))
    assert running.value.code == "workspace_busy"
    store.advance(remote["run_id"], remote["revision"], "needs_reconciliation")
    project.record_plan(review(implementation))
    assert project.plan_status("answer")["tasks"][0]["review"]["current"]
    local = test_query_store.ready_local(store, "local")
    active = store.advance(local["run_id"], local["revision"], "running")
    store.advance(local["run_id"], active["revision"], "needs_reconciliation")
    summary = project.plan_status("answer")["tasks"][0]
    assert not summary["review"]["current"] and summary["unavailable"] == "workspace_busy"
    with pytest.raises(GovernanceError) as uncertain:
        project.record_plan(review(implementation, 2))
    assert uncertain.value.code == "workspace_busy"


def test_replay_after_concurrent_append_returns_the_persisted_binding(project, monkeypatch):
    from contextlib import contextmanager

    project.register_plan(plan())
    other = GovernanceService(project.workspace, runtime_dir=project.workspace.parent / "runtime")
    winner = {}

    @contextmanager
    def delayed_lock():
        winner.update(other.record_plan(fact()))
        (project.workspace / "answer.txt").write_text("later", encoding="utf-8")
        with project.workspace_lock:
            yield

    monkeypatch.setattr(project._operations, "lock", delayed_lock())
    assert project.record_plan(fact()) == winner
    assert not other.plan_status("answer", record_id="fact-0")["record_current"]


def test_guided_links_and_oversized_files_fail_closed(project):
    project.register_plan(plan())
    path = project.workspace / "answer.txt"
    path.write_bytes(b"x" * 1_048_577)
    with pytest.raises(GovernanceError) as large:
        project.record_plan(fact())
    assert large.value.code == "target_too_large"
    path.unlink()
    try:
        path.symlink_to(project.workspace / "dependency.txt")
    except OSError:
        pytest.skip("Symlinks unavailable")
    with pytest.raises(GovernanceError) as link:
        project.record_plan(fact())
    assert link.value.code == "target_link_rejected"


def test_bounded_change_keeps_approval_checks_and_completion_authoritative(project):
    proposal = project.prepare_task(test_tasks.task_payload())
    link = {k: proposal[k] for k in ("task_id", "proposal_revision", "proposal_digest")}
    scope = ["answer.txt", "dependency.txt", "check.py"]
    task = dict(plan()["tasks"][0], bounded_change=link, scope=scope)
    data = plan(scope=scope, tasks=[task])
    for bad in (dict(task, scope=["answer.txt"]),
                dict(task, bounded_change=dict(link, proposal_revision=2)),
                dict(task, bounded_change=dict(link, proposal_digest="a" * 64))):
        with pytest.raises(GovernanceError):
            project.register_plan(plan(scope=scope, tasks=[bad]))
    project.register_plan(data)
    with pytest.raises(GovernanceError):
        project.register_plan(dict(data, plan_id="unrelated"))
    with pytest.raises(GovernanceError):
        project.record_plan(fact(declared_tests=["all green"]))
    with pytest.raises(GovernanceError):
        project.execute_task("fix-answer", 1)
    assert (project.workspace / "answer.txt").read_bytes() == b"before"
    assert project.plan_status("answer")["tasks"][0]["bounded_status"] == "pending_approval"
    project.approve_task("fix-answer", 1, link["proposal_digest"])
    completed = project.execute_task("fix-answer", 1)
    receipt = project.record_plan(fact())
    project.record_plan(review(receipt))
    current = project.plan_status("answer", record_id="fact-0")
    assert current["record_current"]
    assert current["record"]["observation"]["manifest"] == completed["current_verification"]["manifest"]
    assert current["tasks"][0]["observed_check_runs"] == completed["completion"]["run_ids"][1:]
    # Copy the idle store to another namespace for the same physical workspace.
    copied = GovernanceService(project.workspace, runtime_dir=project.workspace.parent / "copy")
    shutil.copyfile(project.store.database, copied.store.database)
    historical = copied.task_status("fix-answer", 1)
    for key in ("proposal_digest", "approval", "runs", "completion"):
        assert historical[key] == completed[key]
    assert not copied.plan_status("answer", record_id="fact-1")["record_current"]
    with pytest.raises(GovernanceError) as mismatch:
        copied.record_plan(review(receipt, 2))
    assert mismatch.value.code == "review_binding_mismatch"
    assert project.plan_status("answer", record_id="fact-1")["record_current"]
    (project.workspace / "dependency.txt").write_text("different", encoding="utf-8")
    stale = project.plan_status("answer")["tasks"][0]
    assert stale["bounded_status"] == "stale" and stale["observed_check_runs"] == []
    assert not stale["review"]["current"]
    assert project.task_status("fix-answer", 1)["completion"] == completed["completion"]
    assert (project.workspace / "executions.txt").read_text() == "x"


def test_superseded_bounded_proposal_invalidates_pass_even_on_unchanged_files(project):
    done = test_tasks.completed(project)
    link = {k: done[k] for k in ("task_id", "proposal_revision", "proposal_digest")}
    scope = ["answer.txt", "dependency.txt", "check.py"]
    task = dict(plan()["tasks"][0], bounded_change=link, scope=scope)
    project.register_plan(plan(scope=scope, tasks=[task]))
    project.record_plan(review(project.record_plan(fact())))
    assert project.plan_status("answer")["tasks"][0]["review"]["current"]
    replacement = test_tasks.task_payload(proposal_revision=2)
    replacement["changes"][0]["before_sha256"] = test_tasks.sha256(b"after")
    replacement["changes"][0]["content"] = "future"
    project.prepare_task(replacement)
    result = project.plan_status("answer")["tasks"][0]
    assert result["bounded_status"] == "superseded"
    assert not result["review"]["current"]
    assert (project.workspace / "answer.txt").read_bytes() == b"after"


@pytest.mark.parametrize(("change", "selection"), [
    ("revision", {}),
    ("implementation", {}),
    ("review", {"record_id": "fact-1"}),
    ("other_task", {"task_id": "fix"}),
])
def test_plan_status_rejects_changes_between_history_and_observation(project, monkeypatch, change, selection):
    from contextlib import contextmanager

    first = plan()["tasks"][0]
    second = dict(first, task_id="other", depends_on=["fix"])
    data = plan(tasks=[first, second])
    project.register_plan(data)
    implementation = project.record_plan(fact())
    project.record_plan(review(implementation))
    stable = project.plan_status("answer")
    assert stable["tasks"][0]["review"]["current"]
    assert stable["next_task_id"] == "other"

    writer = GovernanceService(project.workspace, runtime_dir=project.workspace.parent / "runtime")
    source = project.workspace / "answer.txt"
    if change == "revision":
        source.write_bytes(b"intermediate")

    @contextmanager
    def delayed_lock():
        if change == "revision":
            writer.register_plan(dict(data, plan_revision=2))
            # The bytes match the old PASS again only after its revision was superseded.
            source.write_bytes(b"before")
        elif change == "review":
            writer.record_plan(review(implementation, 2, verdict="CHANGES_REQUESTED", findings=["Bug"]))
        else:
            writer.record_plan(fact(2, task_id="other" if change == "other_task" else "fix"))
        with project.workspace_lock:
            yield

    with monkeypatch.context() as patch:
        patch.setattr(project._operations, "lock", delayed_lock())
        with pytest.raises(GovernanceError) as conflict:
            project.plan_status("answer", **selection)
        assert conflict.value.code == "revision_conflict"

    original = project.plan_status("answer", 1, record_id="fact-1")
    assert original["record"]["verdict"] == "PASS"
    assert original["record_current"] is (change == "other_task")
    if change == "revision":
        history = project.plan_status("answer", 1)
        assert not history["is_current"] and not history["tasks"][0]["review"]["current"]
        assert history["next_task_id"] is None
    assert project.plan_status("answer")["next_task_id"] == ("other" if change == "other_task" else "fix")


def test_progress_committed_during_file_observation_invalidates_explicit_revision(project, monkeypatch):
    project.register_plan(plan())
    project.record_plan(review(project.record_plan(fact())))
    writer = GovernanceService(project.workspace, runtime_dir=project.workspace.parent / "runtime")
    observe = project._operations.observe

    def observe_and_append(paths):
        manifest = observe(paths)
        writer.record_plan(fact(2, "progress", pending=["Check the inputs again"]))
        return manifest

    with monkeypatch.context() as patch:
        patch.setattr(project._operations, "observe", observe_and_append)
        with pytest.raises(GovernanceError) as conflict:
            project.plan_status("answer", 1)
        assert conflict.value.code == "revision_conflict"

    current = project.plan_status("answer", 1)
    assert current["version"] == 3 and current["next_task_id"] == "fix"
    assert current["tasks"][0]["state"] == "pending"
