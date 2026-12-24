"""Read the native Windows machine, independent of the calling process and WMI."""

import ctypes
from ctypes.wintypes import BOOL, DWORD, HANDLE, LPVOID, USHORT

from aag.domain.errors import GovernanceError


class _SystemInfo(ctypes.Structure):
    # GetNativeSystemInfo writes the entire SYSTEM_INFO, including pointer-sized fields.
    _fields_ = [
        ("wProcessorArchitecture", USHORT),
        ("wReserved", USHORT),
        ("dwPageSize", DWORD),
        ("lpMinimumApplicationAddress", LPVOID),
        ("lpMaximumApplicationAddress", LPVOID),
        ("dwActiveProcessorMask", ctypes.c_size_t),
        ("dwNumberOfProcessors", DWORD),
        ("dwProcessorType", DWORD),
        ("dwAllocationGranularity", DWORD),
        ("wProcessorLevel", USHORT),
        ("wProcessorRevision", USHORT),
    ]


def _unavailable(reason):
    return GovernanceError(
        "architecture_unavailable",
        f"{reason}. Check native Windows API access and host compatibility, then review a new plan.",
    )


def _legacy_machine(kernel):
    # Pre-1709 only. Emulation can hide ARM64 from GetNativeSystemInfo on newer Windows.
    query = kernel.GetNativeSystemInfo
    query.argtypes = [ctypes.POINTER(_SystemInfo)]
    query.restype = None
    info = _SystemInfo(wProcessorArchitecture=0xFFFF)  # PROCESSOR_ARCHITECTURE_UNKNOWN
    query(ctypes.pointer(info))
    return {0: "x86", 9: "AMD64", 12: "ARM64"}.get(info.wProcessorArchitecture)


def native_architecture():
    try:
        kernel = ctypes.WinDLL("kernel32")
        try:
            query = kernel.IsWow64Process2
        except AttributeError:
            machine = _legacy_machine(kernel)
        else:
            current = kernel.GetCurrentProcess
            current.argtypes = []
            current.restype = HANDLE
            query.argtypes = [HANDLE, ctypes.POINTER(USHORT), ctypes.POINTER(USHORT)]
            query.restype = BOOL
            process, native = USHORT(), USHORT()
            if not query(current(), ctypes.pointer(process), ctypes.pointer(native)):
                raise _unavailable("IsWow64Process2 failed")
            machine = {0x014C: "x86", 0x8664: "AMD64", 0xAA64: "ARM64"}.get(native.value)
    except (AttributeError, OSError) as exc:
        raise _unavailable("Windows architecture APIs unavailable") from exc
    if machine is None:
        raise _unavailable("Unrecognized native Windows architecture")
    return machine
