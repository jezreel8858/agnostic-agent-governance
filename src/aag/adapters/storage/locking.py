"""Nonblocking process locks; file presence is not ownership or a time-based lease."""

from __future__ import annotations

import errno
import os
import threading
from pathlib import Path

from aag.domain.errors import GovernanceError


class WorkspaceLock:
    """Hold one workspace across effects without keeping a database transaction open.

    A lock is reentrant only for the same object and thread. The persistent file
    must not be deleted on release: ownership is held by the operating system,
    which also releases it when the process exits or crashes.
    """

    def __init__(self, path: Path):
        self.path = Path(path)
        self._mutex = threading.RLock()
        self._pid = os.getpid()
        self._owner: int | None = None
        self._depth = 0
        self._descriptor: int | None = None

    def _after_fork(self) -> None:
        if self._pid != os.getpid():
            # Drop the inherited reference without unlocking the parent's flock.
            if self._descriptor is not None:
                os.close(self._descriptor)
            self._mutex = threading.RLock()
            self._descriptor = None
            self._owner = None
            self._depth = 0
            self._pid = os.getpid()

    def acquire(self) -> WorkspaceLock:
        self._after_fork()
        if not self._mutex.acquire(blocking=False):
            raise GovernanceError("workspace_busy", "Another thread owns the workspace")
        if self._depth:
            self._depth += 1
            return self
        descriptor = None
        attempting_lock = False
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            descriptor = os.open(self.path, os.O_RDWR | os.O_CREAT | getattr(os, "O_CLOEXEC", 0), 0o600)
            if os.name == "nt":
                import msvcrt

                # msvcrt permits a locked region beyond EOF; no initialization
                # write may race with another process that already owns byte 0.
                os.lseek(descriptor, 0, os.SEEK_SET)
                attempting_lock = True
                msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                attempting_lock = True
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if descriptor is not None:
                os.close(descriptor)
            self._mutex.release()
            if attempting_lock and exc.errno in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                raise GovernanceError("workspace_busy", "Another process owns the workspace") from exc
            raise GovernanceError("workspace_lock_unavailable", str(exc)) from exc
        except BaseException:
            if descriptor is not None:
                os.close(descriptor)
            self._mutex.release()
            raise
        self._descriptor = descriptor
        self._owner = threading.get_ident()
        self._depth = 1
        return self

    def require_outermost(self) -> None:
        """Recovery must not run inside an active effect on the owning thread."""
        if self._owner != threading.get_ident() or self._depth != 1:
            raise GovernanceError("workspace_busy", "Recovery requires a separate operation")

    def release(self) -> None:
        if self._pid != os.getpid() or self._owner != threading.get_ident() or not self._depth:
            raise GovernanceError("workspace_lock_not_owned", "The current thread does not own this lock")
        self._depth -= 1
        if self._depth:
            self._mutex.release()
            return
        descriptor = self._descriptor
        self._descriptor = None
        self._owner = None
        try:
            if os.name == "nt":
                import msvcrt

                os.lseek(descriptor, 0, os.SEEK_SET)
                msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(descriptor, fcntl.LOCK_UN)
        finally:
            try:
                os.close(descriptor)
            finally:
                self._mutex.release()

    def __enter__(self) -> WorkspaceLock:
        return self.acquire()

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.release()
