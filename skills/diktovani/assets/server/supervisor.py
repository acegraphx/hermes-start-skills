"""Keep the live-dictation server running (Scheduled Task `Hermes_Diktovani`, at logon, hidden, pythonw.exe).

Stdlib only: the task starts it with the base interpreter (python\\cpython-3.12.*\\pythonw.exe), not the venv
launcher, so stopping the task ends this very process. The server child runs from venv\\Scripts\\pythonw.exe.
- One supervisor per user session and install folder (named mutex); a second start exits at once.
- This process puts itself into a kill-on-close job object before starting anything, so every descendant (venv
  launcher and server) dies with it: stopping the task (or killing this process) stops the server too.
- A child that exits is restarted after 5 s, doubling up to 5 min while it keeps failing; the delay resets once a
  child has run for 10 minutes. No tight loop, ever.
- Logs: logs\\supervisor.log (start/exit lines only).
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import datetime as dt
import hashlib
import os
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
PYW = os.path.join(BASE, "venv", "Scripts", "pythonw.exe")
LOG = os.path.join(BASE, "logs", "supervisor.log")
# Per install folder, so a test copy elsewhere never blocks (or is blocked by) the real one.
MUTEX = "Local\\HermesDiktovaniSupervisor-" + hashlib.sha256(BASE.lower().encode("utf-8")).hexdigest()[:12]
HEALTHY_RUN_S = 600
BACKOFF_START_S, BACKOFF_MAX_S = 5.0, 300.0


def log(message: str) -> None:
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    if os.path.exists(LOG) and os.path.getsize(LOG) > 500_000:
        os.replace(LOG, LOG + ".1")
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(f"{dt.datetime.now().isoformat(timespec='seconds')} {message}\n")


class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wt.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wt.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wt.DWORD), ("SchedulingClass", wt.DWORD)]


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                                               "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION), ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


def _k32():
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wt.HANDLE
    k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wt.LPCWSTR]
    k32.SetInformationJobObject.restype = wt.BOOL
    k32.SetInformationJobObject.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
    k32.GetCurrentProcess.restype = wt.HANDLE
    k32.GetCurrentProcess.argtypes = []
    k32.AssignProcessToJobObject.restype = wt.BOOL
    k32.AssignProcessToJobObject.argtypes = [wt.HANDLE, wt.HANDLE]
    k32.CreateMutexW.restype = wt.HANDLE
    k32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
    return k32


def kill_on_close_job() -> int:
    k32 = _k32()
    job = k32.CreateJobObjectW(None, None)
    if not job:
        raise OSError(ctypes.get_last_error(), "CreateJobObjectW failed")
    info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not k32.SetInformationJobObject(wt.HANDLE(job), 9, ctypes.byref(info), ctypes.sizeof(info)):
        raise OSError(ctypes.get_last_error(), "SetInformationJobObject failed")
    return job


def join_job(job: int) -> None:
    """Put this process into the job; children inherit it (no race with the venv launcher's own child)."""
    k32 = _k32()
    if not k32.AssignProcessToJobObject(job, k32.GetCurrentProcess()):
        raise OSError(ctypes.get_last_error(), "AssignProcessToJobObject failed")


def single_instance() -> bool:
    k32 = _k32()
    handle = k32.CreateMutexW(None, False, MUTEX)
    single_instance.handle = handle  # keep it open for the process lifetime
    return bool(handle) and ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


def main() -> None:
    if not single_instance():
        log("another supervisor is running; exiting")
        return
    job = kill_on_close_job()
    join_job(job)
    single_instance.job = job  # the handle must stay open for the process lifetime
    delay = BACKOFF_START_S
    log(f"supervisor start pid={os.getpid()}")
    while True:
        started = time.monotonic()
        try:
            proc = subprocess.Popen([PYW, "-I", "-B", os.path.join(BASE, "run_server.py")], cwd=BASE,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    creationflags=0x08000000)  # CREATE_NO_WINDOW
            log(f"server start pid={proc.pid}")
            code = proc.wait()
            log(f"server exit pid={proc.pid} code={code} after {time.monotonic() - started:.0f} s")
        except Exception as exc:  # noqa: BLE001 - keep supervising
            log(f"server launch failed: {type(exc).__name__}: {exc}")
        if time.monotonic() - started >= HEALTHY_RUN_S:
            delay = BACKOFF_START_S
        log(f"restart in {delay:.0f} s")
        time.sleep(delay)
        delay = min(delay * 2, BACKOFF_MAX_S)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        log(f"supervisor crashed: {type(exc).__name__}: {exc}")
        sys.exit(1)
