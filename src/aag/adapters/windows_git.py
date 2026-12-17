"""Windows Git containment, including inside the standalone launcher's job."""

import _winapi
import ctypes
import msvcrt
import os
import subprocess
import sys
import time
from concurrent.futures import CancelledError
from contextlib import ExitStack, contextmanager
from ctypes.wintypes import DWORD, HANDLE
from math import ceil

_kernel = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel.CreateJobObjectW.restype = HANDLE
_CREATE_SUSPENDED = 0x4
_KILL_ON_JOB_CLOSE = 0x2000


def _new_job(resources):
    handle = _kernel.CreateJobObjectW(None, None)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    resources.callback(_winapi.CloseHandle, handle)
    # JOBOBJECT_EXTENDED_LIMIT_INFORMATION (9). LimitFlags at byte 16
    # on both x86 and x64, as in the launcher's x64 implementation.
    limits = (DWORD * (36 if ctypes.sizeof(HANDLE) == 8 else 28))()
    limits[4] = _KILL_ON_JOB_CLOSE
    if not _kernel.SetInformationJobObject(HANDLE(handle), 9, limits, ctypes.sizeof(limits)):
        raise ctypes.WinError(ctypes.get_last_error())
    return handle


def _inherit(resources, fd):
    current = _winapi.GetCurrentProcess()
    copy = _winapi.DuplicateHandle(current, msvcrt.get_osfhandle(fd), current,
                                   0, True, _winapi.DUPLICATE_SAME_ACCESS)
    resources.callback(_winapi.CloseHandle, copy)
    return copy


@contextmanager
def job(command, env, stop):
    # Popen closes the primary thread handle. Keep it until assignment so
    # no Git code can run (or fork) before containment, even on failure.
    with ExitStack() as resources:
        job_handle = _new_job(resources)
        with ExitStack() as launch:
            read, write = os.pipe()
            resources.callback(os.close, read)
            launch.callback(os.close, write)
            null = launch.enter_context(open(os.devnull, "r+b"))
            output = _inherit(launch, write)
            sink = _inherit(launch, null.fileno())
            info = subprocess.STARTUPINFO(
                dwFlags=subprocess.STARTF_USESTDHANDLES, hStdInput=sink,
                hStdOutput=output, hStdError=sink, lpAttributeList={"handle_list": [output, sink]},
            )
            argv = subprocess.list2cmdline(command)
            sys.audit("subprocess.Popen", command[0], argv, None, env)
            process = None
            try:
                process, thread, _, _ = _winapi.CreateProcess(
                    command[0], argv, None, None, True, _CREATE_SUSPENDED | subprocess.CREATE_NO_WINDOW,
                    env, None, info,
                )
                resources.callback(_winapi.CloseHandle, process)
                launch.callback(_winapi.CloseHandle, thread)
                if not _kernel.AssignProcessToJobObject(HANDLE(job_handle), HANDLE(process)):
                    raise ctypes.WinError(ctypes.get_last_error())
            except BaseException:
                # A restrictive enclosing job may reject nesting. Never break
                # away from it or resume the uncontained child.
                if process is not None:
                    _winapi.TerminateProcess(process, 1)
                    _winapi.WaitForSingleObject(process, 1000)
                raise
            if _kernel.ResumeThread(HANDLE(thread)) == -1:
                raise ctypes.WinError(ctypes.get_last_error())

        def wait(deadline):
            while True:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError
                if stop is not None:
                    if stop.is_set():
                        raise CancelledError
                    left = min(left, .05)
                if _winapi.WaitForSingleObject(process, ceil(left * 1000)) != _winapi.WAIT_TIMEOUT:
                    return _winapi.GetExitCodeProcess(process)

        # Anonymous pipes support nonblocking reads on Windows since Python
        # 3.12, but select() only handles sockets. Bound the idle poll interval.
        try:
            yield read, lambda left: time.sleep(min(0.002, left)), wait
        finally:
            _kernel.TerminateJobObject(HANDLE(job_handle), 1)
            _winapi.WaitForSingleObject(process, 1000)
