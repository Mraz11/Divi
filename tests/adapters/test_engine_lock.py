# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One map-making job at a time on this computer."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path

import psutil
import pytest

from avispria.adapters import engine_lock
from avispria.adapters.engine_lock import Holder, holder, one_at_a_time


@pytest.fixture
def other() -> Iterator[subprocess.Popen[bytes]]:
    """Another program on this computer (a second Dīvi, or a bench in a terminal)."""
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        yield proc
    finally:
        proc.kill()
        proc.wait()


def held_by(lock: Path, pid: int, started: float | None = None) -> None:
    if started is None:
        started = psutil.Process(pid).create_time()
    lock.write_text(
        json.dumps({"pid": pid, "started": started, "folder": "D:\\maps\\b", "since": 0.0}),
        encoding="utf-8",
    )


def test_the_engine_is_held_while_the_job_runs(tmp_path: Path) -> None:
    lock = tmp_path / "home" / "engine.lock"
    with one_at_a_time(lock, tmp_path / "maps", lambda h: None) as free:
        assert free and json.loads(lock.read_text("utf-8"))["pid"] == os.getpid()
        assert holder(lock) is None  # this program never waits for itself
    assert not lock.exists()


def test_a_second_job_waits_for_the_first(tmp_path: Path, other: subprocess.Popen[bytes]) -> None:
    lock = tmp_path / "engine.lock"
    held_by(lock, other.pid)
    found = holder(lock)
    assert found is not None and found.pid == other.pid and found.describe().startswith("in D:")
    heard: list[Holder] = []
    threading.Timer(0.3, lock.unlink).start()  # the first job ends
    with one_at_a_time(lock, tmp_path, heard.append, poll_s=0.05) as free:
        assert free
    assert [h.pid for h in heard] == [other.pid]  # told once
    held_by(lock, other.pid)
    with one_at_a_time(lock, tmp_path, heard.append, lambda: True, poll_s=0.05) as free:
        assert not free  # cancelled while waiting
    assert lock.is_file()  # the other job's lock is left alone


def test_a_lock_left_behind_is_taken_over(tmp_path: Path, other: subprocess.Popen[bytes]) -> None:
    lock = tmp_path / "engine.lock"
    held_by(lock, other.pid, started=1.0)  # the same number, but not the program that took it
    assert holder(lock) is None
    other.kill()
    other.wait()
    held_by(lock, other.pid, started=psutil.Process().create_time())
    assert holder(lock) is None  # that program is gone
    lock.write_text("not json", encoding="utf-8")
    assert holder(lock) is None
    with one_at_a_time(lock, tmp_path, lambda h: None) as free:
        assert free
    assert engine_lock.POLL_S > 0
