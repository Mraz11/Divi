# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Starting a program with everything it starts, and stopping all of it."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import psutil
import pytest

from avispria.adapters import proc_tree

# a program that starts a program of its own (as ODM does) and waits
PARENT = (
    "import subprocess, sys, time\n"
    "wait = 'import time; time.sleep(120)'\n"
    "child = subprocess.Popen([sys.executable, '-c', wait, *sys.argv[1:]])\n"
    "print(child.pid, flush=True)\n"
    "time.sleep(120)\n"
)


class FakeApi:
    """Windows' job-object calls (their Windows names), recorded."""

    def __init__(self, *, create: int = 7, setup: int = 1, open_: int = 9, assign: int = 1) -> None:
        self.answers = {"create": create, "setup": setup, "open": open_, "assign": assign}
        self.calls: list[str] = []

    def CreateJobObjectW(self, *_: Any) -> int:
        self.calls.append("create")
        return self.answers["create"]

    def SetInformationJobObject(self, *_: Any) -> int:
        self.calls.append("setup")
        return self.answers["setup"]

    def OpenProcess(self, *_: Any) -> int:
        self.calls.append("open")
        return self.answers["open"]

    def AssignProcessToJobObject(self, *_: Any) -> int:
        self.calls.append("assign")
        return self.answers["assign"]

    def TerminateJobObject(self, *_: Any) -> int:
        self.calls.append("terminate")
        return 1

    def CloseHandle(self, *_: Any) -> int:
        self.calls.append("close")
        return 1


def _start(args: list[str], api: Any = None) -> tuple[subprocess.Popen[str], int]:
    proc = proc_tree.start(
        [sys.executable, "-c", PARENT, *args], api=api, stdout=subprocess.PIPE, text=True
    )
    assert proc.stdout is not None
    child = int(proc.stdout.readline())
    return proc, child


def _done(proc: subprocess.Popen[str]) -> None:
    try:
        if proc.poll() is None:
            proc_tree.stop_pid(proc.pid)
        proc.wait(timeout=10)
    finally:
        if proc.stdout is not None:
            proc.stdout.close()


def _gone(pid: int, wait_s: float = 10.0) -> bool:
    end = time.monotonic() + wait_s
    while time.monotonic() < end:
        try:
            if psutil.Process(pid).status() == psutil.STATUS_ZOMBIE:
                return True
        except psutil.NoSuchProcess:
            return True
        time.sleep(0.05)
    return False


def test_stopping_a_program_stops_what_it_started() -> None:
    proc, child = _start([])
    assert psutil.pid_exists(child)
    proc_tree.stop(proc)
    assert _gone(proc.pid) and _gone(child)
    _done(proc)
    assert proc.pid not in proc_tree._LIVE


def test_everything_still_running_stops_with_divi() -> None:
    proc, child = _start([])
    proc_tree.stop_all()
    assert _gone(child) and _gone(proc.pid)
    _done(proc)
    assert not proc_tree._LIVE


def test_on_windows_the_program_runs_in_a_job_that_ends_with_divi() -> None:
    api = FakeApi()
    proc, child = _start([], api)
    assert api.calls == ["create", "setup", "open", "assign", "close"]
    assert proc.pid in proc_tree._JOBS
    proc_tree.stop(proc)
    assert "terminate" in api.calls and proc.pid not in proc_tree._JOBS
    assert _gone(child)
    _done(proc)


def test_a_job_that_cannot_be_made_or_used_is_done_without(tmp_path: Path) -> None:
    for api in (FakeApi(create=0), FakeApi(setup=0), FakeApi(open_=0), FakeApi(assign=0)):
        proc = proc_tree.start([sys.executable, "-c", "pass"], api=api)
        proc.wait(timeout=10)
        assert proc.pid not in proc_tree._JOBS
        proc_tree.finished(proc)
    used = FakeApi()
    proc = proc_tree.start([sys.executable, "-c", "pass"], api=used)
    proc.wait(timeout=10)
    proc_tree.finished(proc)  # ended by itself: its job is closed
    assert used.calls[-2:] == ["terminate", "close"]


@pytest.mark.skipif(sys.platform == "win32", reason="Windows always has job objects")
def test_elsewhere_no_job_is_made() -> None:
    assert proc_tree._new_job(None) is None


def test_engine_programs_left_in_a_folder_are_found_and_stopped(tmp_path: Path) -> None:
    folder, engine, other = tmp_path / "maps", tmp_path / "ODM-3.6.2", tmp_path / "maps2"
    for path in (folder, engine, other):
        path.mkdir()
    mine = subprocess.Popen(
        [sys.executable, "-c", PARENT, str(folder / "results"), str(engine)],
        stdout=subprocess.PIPE,
        text=True,
    )
    assert mine.stdout is not None
    child = int(mine.stdout.readline())
    elsewhere, _ = _start([str(other / "results"), str(engine)])  # another folder: not touched
    not_engine, _ = _start([str(folder / "notes.txt")])  # names the folder, but not the engine
    try:
        found = {p.pid for p in proc_tree.leftovers(folder, engine)}
        # on Windows a virtual environment's python.exe starts the real one: two per program
        assert {mine.pid, child} <= found and len(found) in (2, 4)
        others = {p.pid for p in proc_tree.family(elsewhere.pid) + proc_tree.family(not_engine.pid)}
        assert not found & others
        assert proc_tree.stop_leftovers(folder, engine) == len(found)
        assert all(_gone(pid) for pid in found)
        assert elsewhere.poll() is None and not_engine.poll() is None
    finally:
        for proc in (elsewhere, not_engine):
            proc_tree.stop(proc)
            _done(proc)
        _done(mine)


def test_divi_itself_is_never_a_leftover(tmp_path: Path) -> None:
    engine = tmp_path / "ODM"
    # a Dīvi whose own command line names the folder and the engine (divi resume <folder>)
    looks = (
        "import sys; from pathlib import Path; from avispria.adapters import proc_tree; "
        "print(len(proc_tree.leftovers(Path(sys.argv[1]), Path(sys.argv[2]))))"
    )
    done = subprocess.run(
        [sys.executable, "-c", looks, str(tmp_path), str(engine)],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    assert done.stdout.strip() == "0"
    assert proc_tree._inside(None, engine) is False
    assert proc_tree._inside(str(tmp_path / "x"), engine) is False
    assert proc_tree._inside(str(engine / "bin" / "x.exe"), engine) is True
