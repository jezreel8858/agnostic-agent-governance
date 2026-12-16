"""Two real processes claim one checkout. The winner exits without releasing it."""

import multiprocessing
import os
import shutil
import subprocess

import pytest
from test_parallel_worktrees import coordination, direct_target, git_repository
from test_service import approve

from aag.application.service import GovernanceService, parallel_runtime
from aag.domain.errors import GovernanceError

_START = 1_900_000_000


def _client(base):
    runtime = parallel_runtime("w", runtime_dir=base / "runtime", config_file=base / "operator.toml")
    runtime.clock = lambda: _START
    return runtime


def _claim(base, claim, gate, channel):
    client = _client(base)
    gate.wait()
    try:
        lease = client.request(claim)
    except GovernanceError as exc:
        channel.send({"error": exc.code})
        channel.close()
        return
    channel.send(lease)
    if channel.poll(90) and channel.recv() == "crash":
        os._exit(23)
    raise RuntimeError("No simulated interruption received")


def _race(base, claims):
    ctx = multiprocessing.get_context("spawn")
    gate = ctx.Barrier(2, timeout=90)
    processes = []
    try:
        for claim in claims:
            parent, child = ctx.Pipe()
            process = ctx.Process(target=_claim, args=(base, claim, gate, child))
            process.start()
            child.close()
            processes.append((process, parent))
        results = []
        for process, channel in processes:
            assert channel.poll(90), "Timed out waiting for a claimant"
            result = channel.recv()
            if "error" not in result:
                channel.send("crash")
            process.join(30)
            assert process.exitcode == (0 if "error" in result else 23)
            results.append(result)
        return results
    finally:
        for process, channel in processes:
            channel.close()
            if process.is_alive():
                process.terminate()
                process.join(10)
            process.close()


def _assert_rejected(code, operation, *args):
    with pytest.raises(GovernanceError) as rejected:
        operation(*args)
    assert rejected.value.code == code


def _direct_writer(target, channel):
    direct = GovernanceService(target, runtime_dir=target.parent / "runtime")
    run = approve(direct)
    with direct.workspace_lock:
        channel.send("locked")
        assert channel.poll(90) and channel.recv() == "unlock"
    channel.send("ready")
    for _ in range(2):
        assert channel.poll(90) and channel.recv() == "execute"
        try:
            channel.send(direct.execute(run["run_id"])["status"])
        except GovernanceError as exc:
            channel.send(exc.code)
    channel.close()


@pytest.mark.skipif(not shutil.which("git"), reason="Git integration disabled")
def test_direct_writer_and_adoption_share_one_uninterrupted_lock(tmp_path, monkeypatch):
    root = git_repository(tmp_path)
    restart, args = coordination(root)
    target = direct_target(root)
    service = restart()
    intent = service.index.intent
    ctx = multiprocessing.get_context("spawn")
    parent, child = ctx.Pipe()
    process = ctx.Process(target=_direct_writer, args=(target, child))

    def probe(*values):
        # The checks have completed, but intent is not yet visible.
        parent.send("execute")
        assert parent.poll(90) and parent.recv() == "workspace_busy"
        intent(*values)

    process.start()
    child.close()
    try:
        assert parent.poll(90) and parent.recv() == "locked"
        with pytest.raises(GovernanceError) as locked:
            service.worktree("adopt", *args, path=target, allow_dirty=True)
        assert locked.value.code == "workspace_busy"
        assert not service.index.detail(service.windows.selected(), args[0])["trees"]
        parent.send("unlock")
        assert parent.poll(90) and parent.recv() == "ready"
        monkeypatch.setattr(service.index, "intent", probe)
        service.worktree("adopt", *args, path=target, allow_dirty=True)
        parent.send("execute")
        assert parent.poll(90) and parent.recv() == "work_context_required"
        process.join(30)
        assert process.exitcode == 0
        assert (target / "answer.txt").read_bytes() == b"before"
    finally:
        parent.close()
        if process.is_alive():
            process.terminate()
            process.join(10)
        process.close()


@pytest.mark.skipif(not shutil.which("git"), reason="Git integration disabled")
def test_two_claimants_crash_expiry_and_delayed_same_holder(tmp_path):
    base = tmp_path.resolve()
    root = base / "backend"
    root.mkdir()
    for args in (["init", "-b", "develop"], ["commit", "--allow-empty", "-m", "base"],
                 ["update-ref", "refs/remotes/origin/develop", "HEAD"]):
        subprocess.run(
            ["git", "-C", str(root), "-c", "user.name=AAG", "-c",
             "user.email=test@example.invalid", *args], check=True, timeout=30, capture_output=True,
            env={**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"},
        )
    (base / "operator.toml").write_text(
        f"[parallel]\nworktree_dir = '{(base / 'wt').as_posix()}'\nlease_seconds = 30\n",
        encoding="utf-8",
    )
    setup = _client(base)
    setup.windows.setup(root)
    project = setup.windows.sync()["projects"][0]["project_ref"]
    common = {"schema_version": "1", "window": "w"}
    work = setup.request({**common, "action": "create", "request_id": "race"})["work_id"]
    common["work_id"] = work
    writers = [setup.request({**common, "action": "join", "role": "implementation",
                              "request_id": key})["session_ref"] for key in ("A", "B")]
    tree = setup.worktree("create", work, project, branch="feat/race")
    target = {**common, "project_ref": project, "worktree_ref": tree["worktree_ref"]}
    claims = [{**target, "action": "claim", "task_id": "same", "session_ref": writer,
               "generation": 0} for writer in writers]
    results = _race(base, claims)
    winners = [i for i, result in enumerate(results) if "context" in result]
    assert len(winners) == 1, results
    first = winners[0]
    second = 1 - first
    assert results[second]["error"] in {"workspace_busy", "checkout_reserved"}
    lease = results[first]
    assert lease["generation"] == 1 and lease["expires"] == _START + 30
    client = _client(base)
    assert client.request(claims[first]) == lease  # lost reply does not renew
    previous = client.route(lease["context"])
    recovery = {**target, "session_ref": writers[second], "action": "recover", "generation": 1}
    _assert_rejected("reservation_not_abandoned", client.request, recovery)
    client.clock = lambda: _START + 30
    _assert_rejected("checkout_reserved", client.request, claims[second])
    _assert_rejected("reservation_expired", previous.execute, "not-run")
    replaced = client.request(recovery)
    assert replaced["generation"] == 2 and replaced["task_id"] == "same"
    _assert_rejected("reservation_stale", previous.execute, "not-run")
    restored = client.request({**target, "action": "transfer", "generation": 2,
                               "session_ref": writers[second], "to_session": writers[first]})
    assert restored["generation"] == 3 and restored["context"]["session_ref"] == writers[first]
    # A delayed request must fail even when the same writer owns the checkout again.
    _assert_rejected("reservation_stale", client.request, claims[first])
    _assert_rejected("reservation_stale", previous.execute, "not-run")
    released = client.request({**target, "action": "release", "generation": 3,
                               "session_ref": writers[first]})
    assert released["generation"] == 4 and not released["occupied"]
