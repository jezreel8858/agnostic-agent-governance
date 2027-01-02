"""Interrupt the real bounded-change lifecycle inside a leased worktree."""

import asyncio
import json
import shutil
from collections import Counter
from pathlib import Path

import pytest
from test_governed_journey import checkout, operator
from test_parallel_race import _assert_rejected
from test_parallel_scenario import binding, change, participant, request, reserved, server

from aag.adapters.execution import local
from aag.application.service import Ecosystem

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="Git unavailable")
TASK = ("fix-answer", 1)


def assert_blocked(runtime, receipt, activity):
    ctx = receipt["context"]
    other = runtime.request(participant(ctx, "other"))["session_ref"]
    key = dict(binding(ctx), generation=ctx["generation"], session_ref=ctx["session_ref"])
    for action in (request("release", **key), request("transfer", **key, to_session=other)):
        _assert_rejected("needs_reconciliation", runtime.request, action)
    clock = runtime.clock
    try:
        view = request("status", work_id=ctx["work_id"], session_ref=ctx["session_ref"])
        active, = runtime.request(view)["targets"]
        assert active["guidance"]["activity"] == activity
        assert "release" not in active["guidance"]["hint"]
        runtime.clock = lambda: receipt["expires"]
        expired, = runtime.request(dict(view, project_ref=ctx["project_ref"]))["targets"]
        assert expired["expired"] and expired["guidance"] == active["guidance"]
        assert "reconcile" in expired["guidance"]["hint"]
        _assert_rejected("needs_reconciliation", runtime.request,
                         request("recover", **dict(key, session_ref=other)))
    finally:
        runtime.clock = clock


def reconcile_stdio(config, context):
    pytest.importorskip("mcp")

    async def reconcile():
        async with server(config, window="idea") as session:
            args = {"work_context": context, "project_ref": context["project_ref"],
                    "task_id": TASK[0], "proposal_revision": TASK[1]}
            observed = (await session("task_status", **args))["result"]
            assert observed["status"] == "needs_reconciliation"
            return (await session("task_reconcile", **args))["result"]

    return asyncio.run(reconcile())


@pytest.mark.parametrize("point", ["before_start", "after_write", "running_check", "before_completion"])
def test_reopen_original_target_without_replaying_effects(tmp_path, monkeypatch, point):
    runtime, config, receipt = reserved(tmp_path)
    context = receipt["context"]
    root = Path(receipt["path"])
    (root / "user.txt").write_bytes(b"preserve me")
    if point == "running_check":
        # The real subprocess stops just after recording that it started.
        with (root / "check.py").open("ab") as check:
            check.write(b"raise SystemExit(23)\n")
    primary = checkout(tmp_path / "A")
    proposal = runtime.route(context).prepare_task(change("fixed"))
    digest = proposal["proposal_digest"]
    # Stop before approval and again before execution. Only a local decision can advance the task.
    operator_session = Ecosystem("demo", config_file=config).parallel("idea").route(context)
    assert operator_session.task_status(*TASK)["approval"] is None
    operator_session.approve_task(*TASK, digest)
    service = Ecosystem("demo", config_file=config).parallel("idea").route(context)
    counts = Counter()
    execute = local.execute

    def observe(path, operation, temporary):
        assert path == root
        counts[operation.effect] += 1
        result = execute(path, operation, temporary)
        if operation.effect == "write" and point == "after_write":
            raise OSError("lost write acknowledgement")
        if operation.effect == "execute" and point == "running_check":
            # A process stop escapes ordinary error handling before the check result is persisted.
            assert result["evidence"][0]["exit_code"] == 23
            raise SystemExit("lost check process")
        return result

    def interrupt(*args, **kwargs):
        raise SystemExit("lost executor")

    monkeypatch.setattr(local, "execute", observe)
    with monkeypatch.context() as patch:
        if point == "before_start":
            patch.setattr(service.store, "advance", interrupt)
        if point == "before_completion":
            patch.setattr(service.store, "record_task_completion", interrupt)
        if point == "after_write":
            assert service.execute_task(*TASK)["status"] == "needs_reconciliation"
        else:
            with pytest.raises(SystemExit, match="lost"):
                service.execute_task(*TASK)
    resumed = Ecosystem("demo", config_file=config).parallel("idea").route(context)
    status = resumed.task_status(*TASK)
    assert status["proposal_digest"] == digest and not status["completion"]
    if point == "before_start":
        assert not counts and (root / "answer.txt").read_bytes() == b"before"
        assert all(child["run"]["status"] == "ready" for child in status["runs"])
    elif point == "before_completion":
        assert counts == {"write": 1, "execute": 1}
        assert all(child["run"]["status"] == "succeeded" for child in status["runs"])
    else:
        assert resumed.execute_task(*TASK)["status"] == status["status"]
        assert_blocked(runtime, receipt, "needs_reconciliation" if point == "after_write" else "running")
        if point == "after_write":
            assert counts == {"write": 1}
            reconciled = reconcile_stdio(config, context)
            run = reconciled["runs"][0]["run"]
            assert run["result"]["verification"]["kind"] == "reconciled_content_sha256"
            assert reconciled["proposal_digest"] == digest and not reconciled["completion"]
        else:
            assert status["status"] == "running"
            _assert_rejected("execution_may_be_active", resumed.reconcile_task, *TASK)
            check = status["runs"][1]["run"]
            assert resumed.status(check["run_id"])["status"] == "running"
            saved = tmp_path / "recovery.json"
            saved.write_text(json.dumps(context), encoding="utf-8")
            operator(config, "--work-context", saved, "resolve", check["run_id"],
                     "--digest", check["request_digest"], "--outcome", "succeeded",
                     "--note", "Executor stopped. Operator observed the test marker.")
    report = resumed.execute_task(*TASK)
    if point == "running_check":
        assert report["status"] == "incomplete" and report["completion"] is None
        assert "check_not_observed:1" in report["current_verification"]["reasons"]
    else:
        assert report["status"] == "completed" and report["current_verification"]["valid"]
        assert resumed.execute_task(*TASK)["completion"] == report["completion"]
    assert counts == {"write": 1, "execute": 1}
    assert (root / "count").read_bytes() == b"x"
    assert (root / "answer.txt").read_bytes() == b"fixed"
    assert (root / "user.txt").read_bytes() == b"preserve me"
    assert checkout(tmp_path / "A") == primary


@pytest.mark.parametrize("path", ["answer.txt", "check.py", "dependency.txt"])
def test_drift_after_approval_preserves_user_bytes_and_blocks_all_children(tmp_path, path):
    runtime, _, receipt = reserved(tmp_path)
    service = runtime.route(receipt["context"])
    task = service.prepare_task(change("replacement"))
    service.approve_task(*TASK, task["proposal_digest"])
    (service.workspace / path).write_bytes(b"new user data")
    before = checkout(service.workspace)
    report = service.execute_task(*TASK)
    assert report["status"] == "stale" and not report["current_verification"]["valid"]
    assert all(child["run"]["status"] == "ready" for child in report["runs"])
    assert (service.workspace / path).read_bytes() == b"new user data"
    assert checkout(service.workspace) == before
    assert not (service.workspace / "count").exists()
