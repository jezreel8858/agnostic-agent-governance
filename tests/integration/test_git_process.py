"""Real disposable child processes. No Git config, shell, network or provider."""

import os
import select
import shutil
import signal
import subprocess
import sys
import time
from concurrent.futures import CancelledError, ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

import pytest

from aag.adapters import git_process, worktrees
from aag.domain.errors import GovernanceError

_PYTHON = [sys.executable, "-I", "-S", "-B", "-c"]
_CHILD = """
import os, sys, time
lock = open(sys.argv[1], 'wb')
if os.name == 'posix':
    import fcntl
    fcntl.flock(lock, fcntl.LOCK_EX)
lock.write(b'ready')
lock.flush()
time.sleep(15)
"""
_CONTROLLER = """
import os, subprocess, sys, time
mode, marker, child = sys.argv[1:]
if mode != 'alone':
    output = subprocess.DEVNULL if mode == 'redirect' else None
    subprocess.Popen([sys.executable, '-I', '-S', '-B', '-c', child, marker], stdout=output)
    while not os.path.exists(marker) or not os.stat(marker).st_size:
        time.sleep(.005)
if mode == 'flood':
    os.write(1, b'x' * (2 << 20))
if mode == 'cancel':
    os.write(1, b'!')
if mode not in ('exit', 'redirect'):
    time.sleep(15)
"""


def _run(*args, timeout=8, stop=None):
    return git_process.run_git([*_PYTHON, *args], dict(os.environ),
                               deadline=time.monotonic() + timeout, limit=worktrees._LIMIT, stop=stop)


def test_darwin_exit_monitor_closes_queue_on_timeout(monkeypatch):
    # kqueue exposes close(), but no context manager on Python 3.12/3.13.
    closed = []

    def observe(events, maximum, timeout):
        assert events == [42] and maximum == 1 and 0 < timeout <= 10
        return []

    queue = SimpleNamespace(control=observe, close=lambda: closed.append(True))
    for name in ("KQ_FILTER_PROC", "KQ_EV_ADD", "KQ_EV_ONESHOT", "KQ_NOTE_EXIT"):
        monkeypatch.setattr(select, name, 1, raising=False)
    monkeypatch.setattr(select, "kevent", lambda pid, **kw: pid, raising=False)
    monkeypatch.setattr(select, "kqueue", lambda: queue, raising=False)
    monkeypatch.setattr(git_process, "sys", SimpleNamespace(platform="darwin"))
    with pytest.raises(TimeoutError):
        git_process._observe_exit(42, time.monotonic() + 10)
    assert closed == [True]


def test_darwin_empty_group_can_precede_collectable_leader(monkeypatch):
    def empty_group(pid, sig):
        assert pid == 42 and sig == signal.SIGKILL
        raise PermissionError

    def collect(timeout):
        assert timeout == 0.25
        return 0

    monkeypatch.setattr(git_process, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(signal, "SIGKILL", 9, raising=False)
    monkeypatch.setattr(os, "killpg", empty_group, raising=False)
    leader = SimpleNamespace(pid=42, poll=lambda: None, wait=collect)
    assert git_process._finish_group(leader, 0.25) == 0

    def still_running(timeout):
        raise subprocess.TimeoutExpired("git", timeout)

    leader.wait = still_running
    with pytest.raises(PermissionError):
        git_process._finish_group(leader, 0.25)


def _released(marker):
    assert marker.exists(), "Descendant did not start"
    end = time.monotonic() + 2
    while True:
        try:
            if os.name == "posix":
                import fcntl

                with marker.open("rb") as stream:
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            assert marker.read_bytes() == b"ready"
            marker.unlink()  # Windows denies deletion while the child holds this file.
            return
        except (BlockingIOError, PermissionError):
            if time.monotonic() >= end:
                raise
            time.sleep(0.01)


@pytest.mark.parametrize("mode", ["alone", "blocked", "exit"])
def test_deadline_includes_descendant_pipe_and_preserves_unrelated_process(tmp_path, mode):
    marker = tmp_path / "child"
    with subprocess.Popen([*_PYTHON, "import time; time.sleep(25)"]) as unrelated:
        try:
            start = time.monotonic()
            with ThreadPoolExecutor(max_workers=2) as pool:
                slow = pool.submit(_run, _CONTROLLER, mode, str(marker), _CHILD, timeout=3)
                fast = pool.submit(_run, "import os; os.write(1, b'ok')")
                with pytest.raises(GovernanceError) as failure:
                    slow.result()
                assert failure.value.code == "git_timeout"
                assert time.monotonic() - start < 10  # child keeps the pipe open for 15 s
                assert fast.result() == (0, b"ok")
            if mode != "alone":
                _released(marker)
            assert unrelated.poll() is None
        finally:
            unrelated.kill()


def test_output_limit_and_exact_boundary_reap_descendants(tmp_path):
    assert _run("import os; os.write(1, b'x' * (1 << 20))") == (0, b"x" * (1 << 20))
    marker = tmp_path / "flood"
    with pytest.raises(GovernanceError) as failure:
        _run(_CONTROLLER, "flood", str(marker), _CHILD)
    assert failure.value.code == "git_output_limit"
    _released(marker)


def test_normal_exit_cleans_up_descendant_that_redirected_stdout(tmp_path):
    marker = tmp_path / "redirected"
    assert _run(_CONTROLLER, "redirect", str(marker), _CHILD) == (0, b"")
    _released(marker)


def test_cancellation_after_descendant_started_releases_the_tree(tmp_path, monkeypatch):
    marker = tmp_path / "cancel"
    remaining = git_process._remaining

    def interrupt(deadline):
        if marker.exists() and marker.stat().st_size:
            raise KeyboardInterrupt
        return remaining(deadline)

    # Write one byte to wake the POSIX poll after the child has taken its lock.
    monkeypatch.setattr(git_process, "_remaining", interrupt)
    with pytest.raises(KeyboardInterrupt):
        _run(_CONTROLLER, "cancel", str(marker), _CHILD)
    _released(marker)


@pytest.mark.parametrize("close_stdout", [False, True])
def test_stop_during_pipe_or_exit_wait(tmp_path, close_stdout):
    marker = tmp_path / "blocked"
    stop = Event()
    child = """
import os, sys, time
if sys.argv[2] == 'True':
    os.close(1)
with open(sys.argv[1], 'wb') as lock:
    if os.name == 'posix':
        import fcntl
        fcntl.flock(lock, fcntl.LOCK_EX)
    lock.write(b'ready')
    lock.flush()
    time.sleep(15)
"""
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(_run, child, str(marker), str(close_stdout), stop=stop)
        try:
            end = time.monotonic() + 5
            while not marker.exists() or not marker.stat().st_size:
                assert time.monotonic() < end and not result.done()
                time.sleep(.01)
        finally:
            stop.set()
        with pytest.raises(CancelledError):
            result.result(timeout=2)
    _released(marker)


def test_stopped_read_cannot_spawn_a_new_process(tmp_path):
    marker = tmp_path / "unexpected"
    stop = Event()
    stop.set()
    with pytest.raises(CancelledError):
        _run("import sys; open(sys.argv[1], 'wb').close()", str(marker), stop=stop)
    assert not marker.exists()


@pytest.mark.skipif(not shutil.which("git"), reason="Git integration disabled")
def test_real_git_success_and_failure(tmp_path):
    assert "git version " in worktrees._git(tmp_path, "--version")
    with pytest.raises(GovernanceError) as failure:
        worktrees._git(tmp_path, "rev-parse", "--verify", "refs/heads/missing")
    assert failure.value.code == "git_failed"


@pytest.mark.skipif(os.name != "nt", reason="Windows Job Object")
def test_failed_assignment_never_resumes_uncontained_child(tmp_path, monkeypatch):
    from aag.adapters import windows_git

    marker = tmp_path / "escaped"
    monkeypatch.setattr(windows_git._kernel, "AssignProcessToJobObject", lambda *_: False)
    with pytest.raises(OSError):
        _run("import sys; open(sys.argv[1], 'wb').close()", str(marker))
    assert not marker.exists()
