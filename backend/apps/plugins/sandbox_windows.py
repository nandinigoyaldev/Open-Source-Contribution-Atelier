"""Windows Job Object enforcement for sandboxed plugin hooks.

Only imported on Windows (see ``sandbox._ProcessGuard``). The worker is started
suspended, assigned to a Job Object, then resumed, so every process it spawns
(including the real interpreter behind a venv launcher) is inside the job.
Usage is read from the job rather than from the launcher pid.
"""

# pyright: reportAttributeAccessIssue=false

import ctypes
import logging
from ctypes import wintypes
from typing import Optional

logger = logging.getLogger(__name__)

CREATE_SUSPENDED = 0x4
_PROCESS_ALL_ACCESS = 0x1FFFFF
_JOB_LIMIT_JOB_TIME = 0x4
_JOB_LIMIT_PROCESS_MEMORY = 0x100
_JOB_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
_JobObjectBasicAccountingInformation = 1
_JobObjectExtendedLimitInformation = 9

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.OpenProcess.restype = wintypes.HANDLE
_k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.CreateJobObjectW.restype = wintypes.HANDLE
_k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
_k32.SetInformationJobObject.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    ctypes.c_void_p,
    wintypes.DWORD,
]
_k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
_k32.QueryInformationJobObject.argtypes = [
    wintypes.HANDLE,
    ctypes.c_int,
    ctypes.c_void_p,
    wintypes.DWORD,
    ctypes.c_void_p,
]
_k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
_ntdll = ctypes.WinDLL("ntdll")
_ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]


class _BasicLimit(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _IoCounters(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in ("r", "w", "o", "rb", "wb", "ob")]


class _ExtendedLimit(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BasicLimit),
        ("IoInfo", _IoCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class _BasicAccounting(ctypes.Structure):
    _fields_ = [
        ("TotalUserTime", ctypes.c_int64),
        ("TotalKernelTime", ctypes.c_int64),
        ("ThisPeriodTotalUserTime", ctypes.c_int64),
        ("ThisPeriodTotalKernelTime", ctypes.c_int64),
        ("TotalPageFaultCount", wintypes.DWORD),
        ("TotalProcesses", wintypes.DWORD),
        ("ActiveProcesses", wintypes.DWORD),
        ("TotalTerminatedProcesses", wintypes.DWORD),
    ]


class WindowsJob:
    def __init__(self, pid: int, cpu_seconds: float, memory_mb: int):
        self.attached = False
        self._job = None
        self._handle = _k32.OpenProcess(_PROCESS_ALL_ACCESS, False, pid)
        if not self._handle:
            return
        try:
            job = _k32.CreateJobObjectW(None, None)
            if not job:
                return
            info = _ExtendedLimit()
            info.ProcessMemoryLimit = int(memory_mb) * 1024 * 1024
            # PerJobUserTimeLimit is in 100ns units.
            info.BasicLimitInformation.PerJobUserTimeLimit = int(
                cpu_seconds * 10_000_000
            )
            info.BasicLimitInformation.LimitFlags = (
                _JOB_LIMIT_PROCESS_MEMORY
                | _JOB_LIMIT_JOB_TIME
                | _JOB_LIMIT_KILL_ON_JOB_CLOSE
            )
            ok = _k32.SetInformationJobObject(
                job,
                _JobObjectExtendedLimitInformation,
                ctypes.byref(info),
                ctypes.sizeof(info),
            )
            if ok and _k32.AssignProcessToJobObject(job, self._handle):
                self._job = job
                self.attached = True
            else:
                _k32.CloseHandle(job)
        except Exception:  # pragma: no cover - best effort, watchdog still runs
            logger.warning("Could not attach Windows job object", exc_info=True)

    def resume(self) -> None:
        if self._handle:
            _ntdll.NtResumeProcess(self._handle)

    def memory_bytes(self) -> Optional[int]:
        if not self._job:
            return None
        info = _ExtendedLimit()
        if _k32.QueryInformationJobObject(
            self._job,
            _JobObjectExtendedLimitInformation,
            ctypes.byref(info),
            ctypes.sizeof(info),
            None,
        ):
            return int(info.PeakProcessMemoryUsed)
        return None

    def cpu_seconds(self) -> Optional[float]:
        if not self._job:
            return None
        acct = _BasicAccounting()
        if _k32.QueryInformationJobObject(
            self._job,
            _JobObjectBasicAccountingInformation,
            ctypes.byref(acct),
            ctypes.sizeof(acct),
            None,
        ):
            return (acct.TotalUserTime + acct.TotalKernelTime) / 1e7
        return None

    def terminate(self) -> None:
        if self._job:
            _k32.TerminateJobObject(self._job, 1)

    def close(self) -> None:
        if self._job:
            _k32.CloseHandle(self._job)  # KILL_ON_JOB_CLOSE reaps stragglers
            self._job = None
        if self._handle:
            _k32.CloseHandle(self._handle)
            self._handle = None
