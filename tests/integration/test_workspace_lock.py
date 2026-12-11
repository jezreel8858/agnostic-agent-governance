"""Actual operating-system ownership across threads, processes and abrupt exit."""

import multiprocessing
import queue
import subprocess
import sys
import threading

import pytest

from aag.adapters.storage.locking import WorkspaceLock
from aag.domain.errors import GovernanceError

PROBE = """
import sys
from pathlib import Path
from aag.adapters.storage.locking import WorkspaceLock
from aag.domain.errors import GovernanceError
try:
    with WorkspaceLock(Path(sys.argv[1])):
        print('acquired',flush=True)
except GovernanceError as error:
    print(error.code,flush=True)
"""


def test_same_instance_is_reentrant_but_another_instance_waits_until_outer_release(tmp_path):
    path = tmp_path / "runs.sqlite3.lock"
    lock = WorkspaceLock(path)
    with lock:
        with lock:
            pass
        with pytest.raises(GovernanceError) as caught:
            with WorkspaceLock(path):
                pytest.fail("Another instance acquired the outer lock")
        assert caught.value.code == "workspace_busy"
    with WorkspaceLock(path):
        pass
    assert path.exists()  # Never unlink an inode used by another process for locking.


def test_same_instance_is_not_reentrant_for_another_thread(tmp_path):
    lock = WorkspaceLock(tmp_path / "runs.lock")
    result = queue.Queue()

    def contender():
        try:
            with lock:
                result.put("acquired")
        except GovernanceError as error:
            result.put(error.code)

    with lock:
        thread = threading.Thread(target=contender, daemon=True)
        thread.start()
        thread.join(timeout=5)
        assert not thread.is_alive()
        assert result.get_nowait() == "workspace_busy"
    with lock:
        pass


def test_process_contender_is_denied_without_waiting_and_can_acquire_after_release(tmp_path):
    path = tmp_path / "runs.lock"
    command = [sys.executable, "-c", PROBE, str(path)]
    with WorkspaceLock(path):
        blocked = subprocess.run(command, capture_output=True, text=True, timeout=15, check=True)
        assert blocked.stdout.strip() == "workspace_busy"
    available = subprocess.run(command, capture_output=True, text=True, timeout=15, check=True)
    assert available.stdout.strip() == "acquired"


def test_abrupt_process_exit_releases_os_lock_without_deleting_file(tmp_path):
    path = tmp_path / "runs.lock"
    program = """
import sys
from pathlib import Path
from aag.adapters.storage.locking import WorkspaceLock
lock=WorkspaceLock(Path(sys.argv[1]))
lock.acquire()
print('held',flush=True)
sys.stdin.readline()
"""
    process = subprocess.Popen([sys.executable, "-c", program, str(path)],
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True)
    output = queue.Queue()
    reader = threading.Thread(target=lambda: output.put(process.stdout.readline()), daemon=True)
    reader.start()
    try:
        assert output.get(timeout=15).strip() == "held"
        with pytest.raises(GovernanceError) as caught:
            with WorkspaceLock(path):
                pytest.fail("Held process lock was bypassed")
        assert caught.value.code == "workspace_busy"
        process.kill()  # No finally block or context-manager release runs in the holder.
        process.wait(timeout=15)
        with WorkspaceLock(path):
            pass
        assert path.exists()
    finally:
        if process.poll() is None:
            process.kill()
        process.communicate(timeout=15)
        reader.join(timeout=5)


def _inherited_lock_probe(lock, connection):
    try:
        with lock:
            connection.send("acquired")
    except GovernanceError as error:
        connection.send(error.code)
    finally:
        connection.close()


@pytest.mark.skipif("fork" not in multiprocessing.get_all_start_methods(), reason="POSIX fork behavior")
def test_forked_child_cannot_treat_parent_ownership_as_reentrancy(tmp_path):
    context = multiprocessing.get_context("fork")
    receiver, sender = context.Pipe(duplex=False)
    lock = WorkspaceLock(tmp_path / "runs.lock")
    with lock:
        process = context.Process(target=_inherited_lock_probe, args=(lock, sender))
        process.start()
        sender.close()
        try:
            assert receiver.poll(15)
            assert receiver.recv() == "workspace_busy"
            process.join(timeout=15)
            assert process.exitcode == 0
        finally:
            if process.is_alive():
                process.kill()
                process.join(timeout=15)
            receiver.close()


def test_exception_releases_lock_and_nonowner_cannot_release_it(tmp_path):
    lock = WorkspaceLock(tmp_path / "runs.lock")
    with pytest.raises(RuntimeError, match="body failed"):
        with lock:
            raise RuntimeError("body failed")
    with pytest.raises(GovernanceError) as caught:
        lock.release()
    assert caught.value.code == "workspace_lock_not_owned"
    with lock:
        pass
