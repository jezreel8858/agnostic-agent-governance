"""Two real processes claim one checkout. The winner exits without releasing it."""

import multiprocessing
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest
from test_parallel_worktrees import coordination, direct_target, git_repository
from test_service import approve, request

from aag.application.service import GovernanceService, parallel_runtime
from aag.domain.errors import GovernanceError
from aag.domain.work import claim_identity

_START = 1_900_000_000


def _client(base):
    runtime = parallel_runtime("w", runtime_dir=base / "runtime", config_file=base / "operator.toml")
    runtime.clock = lambda: _START
    return runtime


def _claim(base, claim, gate, channel, publication, position):
    client = _client(base)
    view = client.request({k: claim[k] for k in ("schema_version", "window", "work_id", "session_ref")}
                          | {"action": "status"})
    target, = view["targets"]
    assert view["role"] == "implementation" and target["generation"] == claim["generation"]
    assert target["worktree_ref"] == claim["worktree_ref"] and target["next"] == "claim"
    gate.wait()
    if publication is not None and position:
        assert publication.wait(90)
    try:
        lease = client.request(claim)
    except GovernanceError as exc:
        channel.send({"error": exc.code})
        channel.close()
        return
    if publication is not None:
        # request returned, so the SQLite commit and OS lock release both happened.
        publication.set()
    channel.send(lease)
    if channel.poll(90) and channel.recv() == "crash":
        os._exit(23)
    raise RuntimeError("No simulated interruption received")


def _race(base, claims, *, ordered=False):
    ctx = multiprocessing.get_context("spawn")
    gate = ctx.Barrier(2, timeout=90)
    publication = ctx.Event() if ordered else None
    processes = []
    try:
        for position, claim in enumerate(claims):
            parent, child = ctx.Pipe()
            process = ctx.Process(target=_claim, args=(base, claim, gate, child, publication, position))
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


@pytest.fixture
def contenders(tmp_path):
    if not shutil.which("git"):
        pytest.skip("Git integration disabled")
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
    assert writers[0] != writers[1]
    return base, claims, target, writers


def test_published_reservation_excludes_second_implementation_session(contenders):
    base, claims, target, writers = contenders
    winner, loser = _race(base, claims, ordered=True)
    assert winner["generation"] == 1 and loser == {"error": "checkout_reserved"}
    client = _client(base)
    common = {k: target[k] for k in ("schema_version", "window", "work_id")}
    sessions = client.request(dict(common, action="sessions"))
    assert sessions["writers"] == [{"worktree_ref": target["worktree_ref"],
                                    "session_ref": writers[0], "generation": 1}]
    view, = client.request(dict(common, action="status", session_ref=writers[1]))["targets"]
    assert view["next"] == "read_only" and view["reason"] == "checkout_reserved"
    path = Path(winner["path"]) / "answer.txt"
    path.write_bytes(b"before")
    reader = client.route(view["context"])
    _assert_rejected("reservation_stale", reader.prepare, request())
    assert path.read_bytes() == b"before" and not reader.pending()["items"]


def test_concurrent_index_transactions_compare_the_persisted_lease(contenders):
    base, claims, target, writers = contenders
    gate = Barrier(2, timeout=30)

    def reserve(claim):
        client = _client(base)
        snapshot = client.windows.selected()
        tree, = client.index.detail(snapshot, target["work_id"], claim["session_ref"])["trees"]
        assert tree["lease"]["generation"] == 0
        identity = claim_identity(tree, claim, None)
        gate.wait()
        try:
            lease = client.index.reserve(snapshot, tree, "claim", claim, _START, 30, identity=identity)
        except GovernanceError as exc:
            return exc.code
        return lease["holder"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(reserve, claims))
    client = _client(base)
    saved, = client.index.detail(client.windows.selected(), target["work_id"])["trees"]
    winner = saved["lease"]["holder"]
    assert winner in writers and saved["lease"]["generation"] == 1
    assert sorted(results) == sorted([winner, "checkout_reserved"])


def test_two_claimants_crash_expiry_and_delayed_same_holder(contenders):
    base, claims, target, writers = contenders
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
