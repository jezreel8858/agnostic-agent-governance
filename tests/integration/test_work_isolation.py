"""Overlap actual staged writes under separate locks. No simulated coordination or Git."""

import os
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Event

import pytest
from test_governed_journey import checkout
from test_parallel_race import _assert_rejected
from test_parallel_scenario import binding, change, create, participant, request, setup

from aag.adapters.evidence.filesystem import sha256
from aag.application.service import Ecosystem

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="Git unavailable")


def test_simultaneous_writes_to_two_demands_and_two_projects(tmp_path, monkeypatch):
    runtime, refs, config = setup(tmp_path, multi=True)
    originals = [tmp_path / "A", tmp_path / "B"]
    for path in originals:
        (path / "answer.txt").write_bytes(b"pre-existing user change")
    main_before = [checkout(p) for p in originals]
    trees = [create(runtime, ref, refs[name])[0] for ref, name in
             (("BUG-123", "A"), ("FEAT-456", "A"), ("BUG-789", "B"))]
    roots = [Path(t["path"]) for t in trees]
    assert len(set(roots + originals)) == 5
    baseline = [checkout(p) for p in roots]
    contexts = []
    for tree, content in zip(trees, ["bug", "feature", "backend"]):
        actor = runtime.request(participant(tree, "owner"))["session_ref"]
        ctx = runtime.request(request("claim", **binding(tree), session_ref=actor, generation=0))["context"]
        service = runtime.route(ctx)
        proposal = service.prepare_task(change(content))
        service.approve_task("fix-answer", 1, proposal["proposal_digest"])
        contexts.append(ctx)
    first = contexts[0]
    for field, other in [("worktree_ref", 1), ("project_ref", 2), ("session_ref", 1)]:
        code = "session_mismatch" if field == "session_ref" else "worktree_mismatch"
        _assert_rejected(code, runtime.route, {**first, field: contexts[other][field]})
    reviewer = Ecosystem("demo", config_file=config).parallel("idea")
    review = reviewer.request(participant(trees[0], "reviewer", "review"))["session_ref"]
    view = request("status", work_id=first["work_id"], session_ref=review, project_ref=first["project_ref"])
    _assert_rejected("writer_required", reviewer.request, request(
        "claim", **binding(first), session_ref=review, generation=first["generation"]))
    staged = Barrier(4, timeout=60)
    publish = Event()
    replace = os.replace
    destinations = {root / "answer.txt" for root in roots}

    def overlap(source, target):
        if target in destinations:
            # Every executor has staged the file and owns its real lock before any publication.
            assert Path(source).is_file()
            staged.wait()
            assert publish.wait(60)
        return replace(source, target)

    def execute(context):
        client = Ecosystem("demo", config_file=config).parallel("idea")
        return client.route(context).execute_task("fix-answer", 1)

    monkeypatch.setattr(os, "replace", overlap)
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(execute, context) for context in contexts]
        try:
            staged.wait()
            assert all(path.read_bytes() == b"before" for path in destinations)
            target, = reviewer.request(view)["targets"]
            assert target["next"] == "read_only" and target["generation"] == first["generation"]
            reader = reviewer.route(target["context"])
            _assert_rejected("workspace_busy", reader.execute_task, "fix-answer", 1)
        finally:
            publish.set()
        results = [future.result(timeout=60) for future in futures]
    assert all(r["status"] == "completed" and r["current_verification"]["valid"] for r in results)
    assert reader.task_status("fix-answer", 1)["completion"] == results[0]["completion"]
    _assert_rejected("writer_required", reader.execute_task, "fix-answer", 1)
    assert [checkout(p) for p in originals] == main_before
    for root, before, expected in zip(roots, baseline, [b"bug", b"feature", b"backend"]):
        after = checkout(root)
        assert after["branch"] == before["branch"] and after["head"] == before["head"]
        assert not before["status"] and after["status"].splitlines() == ["M answer.txt", "?? count"]
        assert after["hash"] == sha256(expected) != before["hash"]
        assert (root / "count").read_bytes() == b"x"


def test_transfer_and_return_never_restore_or_grant_authority(tmp_path):
    runtime, refs, config = setup(tmp_path)
    runtime.clock = lambda: 1000
    tree, = create(runtime, "MOVE", refs["A"])
    first, second = [runtime.request(participant(tree, who))["session_ref"] for who in ("alice", "bob")]
    key = binding(tree)
    claim = request("claim", **key, session_ref=first, generation=0)
    receipt = runtime.request(claim)
    context = receipt["context"]
    previous = runtime.route(context)
    task = previous.prepare_task(change("pending"))
    root = Path(tree["path"])
    before = checkout(root)
    client = Ecosystem("demo", config_file=config).parallel("idea")
    client.clock = runtime.clock = lambda: 1010
    assert client.request(claim) == receipt
    renewed = client.request(request("renew", **key, session_ref=first, generation=1))
    assert renewed["generation"] == 1 and renewed["expires"] == receipt["expires"] + 10
    transfer = request("transfer", **key, session_ref=first, generation=1, to_session=second)
    other = client.request(transfer)["context"]
    view = request("status", work_id=tree["work_id"], project_ref=refs["A"])
    former, = client.request(dict(view, session_ref=first))["targets"]
    current_holder, = client.request(dict(view, session_ref=second))["targets"]
    assert former["guidance"]["holder"] == "other" and former["next"] == "read_only"
    assert current_holder["guidance"]["holder"] == "mine" and current_holder["next"] == "continue"
    _assert_rejected("reservation_stale", client.request,
                     request("release", **key, session_ref=first, generation=1))
    _assert_rejected("reservation_stale", previous.approve_task, "fix-answer", 1, task["proposal_digest"])
    _assert_rejected("task_approval_required", client.route(other).execute_task, "fix-answer", 1)
    returned = client.request(dict(transfer, session_ref=second, generation=2, to_session=first))
    assert returned["generation"] == 3
    _assert_rejected("reservation_stale", previous.execute_task, "fix-answer", 1)
    current = client.route(returned["context"])
    assert current.task_status("fix-answer", 1)["approval"] is None
    current.approve_task("fix-answer", 1, task["proposal_digest"])
    client.clock = runtime.clock = lambda: returned["expires"]
    _assert_rejected("reservation_expired", current.execute_task, "fix-answer", 1)
    _assert_rejected("checkout_reserved", client.request, dict(claim, session_ref=second, generation=3))
    recovered = client.request(request("recover", **key, session_ref=second, generation=3))
    assert recovered["generation"] == 4
    _assert_rejected("reservation_stale", current.execute_task, "fix-answer", 1)
    assert checkout(root) == before
    released = client.request(request("release", **key, session_ref=second, generation=4))
    assert not released["occupied"] and released["generation"] == 5
    assert client.request(request("sessions", work_id=tree["work_id"]))["writers"] == []


def test_expiry_preserves_holder_and_allows_release_without_recovery(tmp_path, monkeypatch):
    runtime, refs, _ = setup(tmp_path)
    runtime.clock = lambda: 1000
    tree, = create(runtime, "EXPIRED", refs["A"])
    first, second = [runtime.request(participant(tree, who))["session_ref"] for who in ("a", "b")]
    key = binding(tree)
    view = request("status", work_id=tree["work_id"], project_ref=refs["A"])

    def target(session):
        return runtime.request(dict(view, session_ref=session))["targets"][0]

    free = target(first)
    assert free["next"] == "claim" and free["guidance"]["holder"] == "free"
    receipt = runtime.request(request("claim", **key, session_ref=first, generation=0))
    runtime.clock = lambda: receipt["expires"]
    with monkeypatch.context() as patch:
        # Reading guidance must not initialize or migrate any workspace.
        patch.setattr(runtime.windows, "open_project", lambda *_: pytest.fail("opened project"))
        own = target(first)
        assert own["expired"] and own["next"] == "reconcile_or_recover"
        assert own["guidance"]["holder"] == "mine" and own["guidance"]["activity"] == "idle"
        assert "release" in own["guidance"]["hint"] and "recover" in own["guidance"]["hint"]
        assert target(first)["context"] == receipt["context"]
        other = target(second)
        assert other["guidance"]["holder"] == "other" and other["expired"]
        assert runtime.request(view)["targets"][0]["guidance"]["holder"] == "unconfirmed"
    _assert_rejected("checkout_reserved", runtime.request,
                     request("claim", **key, session_ref=second, generation=1))
    _assert_rejected("reservation_stale", runtime.request,
                     request("release", **key, session_ref=second, generation=1))
    released = runtime.request(request("release", **key, session_ref=first, generation=1))
    assert released["generation"] == 2 and not released["occupied"]
    assert target(second)["guidance"]["holder"] == "free"
