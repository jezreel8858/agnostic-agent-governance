"""One deadline for local Git, its exit and the inherited stdout pipe."""

import os
import subprocess
import sys
import time
from concurrent.futures import CancelledError
from contextlib import closing, contextmanager, suppress
from math import ceil

from aag.domain.errors import GovernanceError


def _interval(deadline, stop):
    if stop is not None and stop.is_set():
        raise CancelledError
    left = _remaining(deadline)
    return left if stop is None else min(left, .05)


def _observe_exit(pid, deadline, stop=None):
    """Wait without reaping. The leader's PID must still reserve the group ID."""
    if sys.platform == "darwin":
        # Python 3.12 on macOS has no os.waitid. ESRCH means exit raced registration.
        import errno
        import select

        event = select.kevent(pid, filter=select.KQ_FILTER_PROC,
                              flags=select.KQ_EV_ADD | select.KQ_EV_ONESHOT,
                              fflags=select.KQ_NOTE_EXIT)
        with closing(select.kqueue()) as queue, suppress(ProcessLookupError):
            changes = [event]
            while not (events := queue.control(changes, 1, _interval(deadline, stop))):
                if stop is None:
                    raise TimeoutError
                changes = []  # Keep watching the same, still unreaped leader.
            if events[0].flags & select.KQ_EV_ERROR and events[0].data != errno.ESRCH:
                raise OSError(events[0].data, "Cannot monitor the Git process")
    else:
        while os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT | os.WNOHANG) is None:
            time.sleep(min(.001, _interval(deadline, stop)))


def _finish_group(proc, timeout):
    import signal

    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except PermissionError as denied:
        if sys.platform != "darwin":
            raise
        # Darwin may report EPERM for a group with no live members *before*
        # waitpid can collect the leader. A single poll would race that exit
        # and replace git_output_limit/git_timeout with git_unavailable.
        try:
            return proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            raise denied from None
    return proc.wait(timeout=timeout)


@contextmanager
def _session(command, env, stop):
    import select
    import signal

    if signal.getsignal(signal.SIGCHLD) == signal.SIG_IGN:
        raise OSError("Git process ownership requires waitable children")
    proc = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, start_new_session=True, bufsize=0)

    def wait(deadline):
        # EOF can also mean a child redirected its stdout. Clean up the group
        # before collecting the leader, including on a successful Git exit.
        _observe_exit(proc.pid, deadline, stop)
        return _finish_group(proc, _remaining(deadline))

    try:
        assert proc.stdout is not None
        with proc.stdout as pipe:
            poll = select.poll()
            poll.register(pipe, select.POLLIN)
            yield pipe.fileno(), lambda delay: poll.poll(ceil(delay * 1000)), wait
    finally:
        # Do not poll/reap the leader while reading. Even if it exits, its PID
        # still identifies this private group while a descendant owns stdout.
        if proc.returncode is None:
            with suppress(subprocess.TimeoutExpired):
                _finish_group(proc, 1)


def _remaining(deadline):
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError
    return left


def run_git(command: list[str], env: dict[str, str], *, deadline: float, limit: int, stop=None):
    """No blocking reads, unbounded communicate/wait or background reader."""
    if os.name == "nt":
        from aag.adapters.windows_git import job as spawn
    else:
        spawn = _session

    output = bytearray()
    try:
        _interval(deadline, stop)
        with spawn(command, env, stop) as (fd, pause, wait):
            os.set_blocking(fd, False)
            while True:
                left = _interval(deadline, stop)
                try:
                    chunk = os.read(fd, min(65536, limit + 1 - len(output)))
                except BlockingIOError:
                    pause(left)
                    continue
                if not chunk:
                    code = wait(deadline)
                    _interval(deadline, stop)
                    return code, output
                output.extend(chunk)
                if len(output) > limit:
                    raise GovernanceError("git_output_limit", "Narrow the Git observation")
    except (TimeoutError, subprocess.TimeoutExpired) as exc:
        raise GovernanceError("git_timeout", "Inspect Git state before retrying") from exc
