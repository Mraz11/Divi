# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A program started together with everything it starts, so that all of it can be stopped.

OpenDroneMap starts programs of its own (the matching, the dense point cloud ...), and those
start more. Stopping only the first one leaves the others working, unseen, with the disk and the
processor. So:

* on Windows each engine runs in a *job object* that closes with Dīvi: when Dīvi stops, however
  it stops (Cancel, the window closed, a crash), Windows stops every program in the job;
* everywhere, ``stop`` first pauses the whole family (so none can start another), then ends it;
* ``stop_all`` runs when Dīvi shuts down, for what is still running;
* ``leftovers`` finds the engine's programs still working in a folder (from a Dīvi that was
  closed before this existed), so they can be stopped before a new run starts there.
"""

from __future__ import annotations

import atexit
import ctypes
import os
import re
import subprocess
from collections.abc import Sequence
from contextlib import suppress
from pathlib import Path
from typing import Any

import psutil

KILL_ON_JOB_CLOSE = 0x2000
EXTENDED_LIMIT_INFORMATION = 9  # JobObjectExtendedLimitInformation
PROCESS_SET_QUOTA, PROCESS_TERMINATE = 0x0100, 0x0001


class _Basic(ctypes.Structure):  # JOBOBJECT_BASIC_LIMIT_INFORMATION
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", ctypes.c_uint32),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", ctypes.c_uint32),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", ctypes.c_uint32),
        ("SchedulingClass", ctypes.c_uint32),
    ]


class _Extended(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    _fields_ = [
        ("BasicLimitInformation", _Basic),
        ("IoInfo", ctypes.c_uint64 * 6),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


def _kernel32() -> Any:  # pragma: no cover - Windows only
    api = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    handle, word = ctypes.c_void_p, ctypes.c_uint32
    api.CreateJobObjectW.restype = handle
    api.CreateJobObjectW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    api.SetInformationJobObject.argtypes = [handle, ctypes.c_int, ctypes.c_void_p, word]
    api.OpenProcess.restype = handle
    api.OpenProcess.argtypes = [word, ctypes.c_int, word]
    api.AssignProcessToJobObject.argtypes = [handle, handle]
    api.TerminateJobObject.argtypes = [handle, ctypes.c_uint]
    api.CloseHandle.argtypes = [handle]
    return api


class Job:
    """A Windows job object that ends its programs when it, or Dīvi, closes."""

    def __init__(self, api: Any) -> None:
        self.api = api
        self.handle = api.CreateJobObjectW(None, None)
        if not self.handle:
            raise OSError("no job object")
        info = _Extended()
        info.BasicLimitInformation.LimitFlags = KILL_ON_JOB_CLOSE
        if not api.SetInformationJobObject(
            self.handle, EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info)
        ):
            api.CloseHandle(self.handle)
            raise OSError("the job object could not be set up")

    def add(self, pid: int) -> bool:
        process = self.api.OpenProcess(PROCESS_SET_QUOTA | PROCESS_TERMINATE, False, pid)
        if not process:
            return False
        try:
            return bool(self.api.AssignProcessToJobObject(self.handle, process))
        finally:
            self.api.CloseHandle(process)

    def end(self) -> None:
        if self.handle:
            self.api.TerminateJobObject(self.handle, 1)
            self.api.CloseHandle(self.handle)
            self.handle = None


_JOBS: dict[int, Job] = {}  # pid -> its job (Windows)
_LIVE: dict[int, subprocess.Popen[Any]] = {}  # every program started here and not yet stopped


def _new_job(api: Any | None) -> Job | None:
    if api is None:
        if os.name != "nt":
            return None
        api = _kernel32()  # pragma: no cover - Windows only
    try:
        return Job(api)
    except OSError:
        return None


def start(cmd: Sequence[str], *, api: Any | None = None, **popen: Any) -> subprocess.Popen[Any]:
    """``subprocess.Popen(cmd, **popen)``, kept so that it and its programs can be stopped."""
    proc: subprocess.Popen[Any] = subprocess.Popen(list(cmd), **popen)
    job = _new_job(api)
    if job is not None:
        if job.add(proc.pid):
            _JOBS[proc.pid] = job
        else:
            job.end()
    _LIVE[proc.pid] = proc
    return proc


def family(pid: int) -> list[psutil.Process]:
    """The program ``pid`` and every program below it (an empty list if it has ended)."""
    try:
        top = psutil.Process(pid)
        return [top, *top.children(recursive=True)]
    except psutil.Error:
        return []


def _end(found: list[psutil.Process]) -> None:
    for each in found:  # paused first, top down, so that none starts another meanwhile
        with suppress(psutil.Error):
            each.suspend()
    for each in found:
        with suppress(psutil.Error):
            each.kill()
    with suppress(psutil.Error):
        psutil.wait_procs(found, timeout=5)


def stop_pid(pid: int) -> None:
    """End ``pid`` and every program below it, also those started while it was being ended."""
    for _ in range(3):
        found = family(pid)
        if not found:
            return
        _end(found)


def stop(proc: subprocess.Popen[Any]) -> None:
    """End ``proc`` (started with ``start``) and every program it started."""
    job = _JOBS.pop(proc.pid, None)
    below = family(proc.pid)[1:]  # noted before the top ends: their parent is then gone
    if job is not None:
        job.end()
    stop_pid(proc.pid)
    _end([p for p in below if p.is_running()])
    with suppress(OSError):
        proc.kill()
    _LIVE.pop(proc.pid, None)


def finished(proc: subprocess.Popen[Any]) -> None:
    """``proc`` ended by itself: forget it (its job, if any, is closed)."""
    job = _JOBS.pop(proc.pid, None)
    if job is not None:
        job.end()
    _LIVE.pop(proc.pid, None)


def stop_all() -> None:
    """Stop every program started here that is still running (Dīvi is shutting down)."""
    for proc in list(_LIVE.values()):
        stop(proc)


atexit.register(stop_all)


def _mentions(root: Path) -> re.Pattern[str]:
    text = str(root.resolve())
    flags = re.IGNORECASE if os.name == "nt" else 0
    return re.compile(re.escape(text) + r"(?=$|[\\/\"'\s])", flags)


def _inside(path: str | None, folder: Path) -> bool:
    if not path:
        return False
    with suppress(ValueError, OSError):
        Path(path).resolve().relative_to(folder.resolve())
        return True
    return False


def leftovers(root: Path, engine: Path) -> list[psutil.Process]:
    """Programs of the engine installed in ``engine`` still working in ``root``: their command
    line names ``root`` (or a path in it), and their program, or their command line, is the
    engine's. Dīvi itself and the programs that started it are never among them."""
    here, theirs = _mentions(root), _mentions(engine)
    mine = {os.getpid()}
    with suppress(psutil.Error):
        mine |= {p.pid for p in psutil.Process().parents()}
    found = []
    for proc in psutil.process_iter(["pid", "cmdline", "exe"]):
        if proc.info["pid"] in mine:
            continue
        line = " ".join(proc.info["cmdline"] or [])
        engines = theirs.search(line) or _inside(proc.info["exe"], engine)
        if line and here.search(line) and engines:
            found.append(proc)
    return found


def stop_leftovers(root: Path, engine: Path) -> int:
    """Stop the engine's programs still working in ``root``; how many were found."""
    found = leftovers(root, engine)
    for proc in found:
        stop_pid(proc.pid)
    return len(found)
