# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One map-making job at a time on this computer.

Two jobs at once share the processor (each takes about twice as long, so a bench measures
nothing true) and add up their memory (a big survey can then run out of it). Dīvi's screen never
starts a second job itself, but a job started from the command line (``divi bench``, ``divi
process``) or from a second Dīvi did. So the engine is run holding a small lock file: a job that
finds it held waits until the other is done, saying which job it waits for, and can be cancelled
while it waits. A lock left by a program that no longer runs (a crash, the computer switched
off) is taken over: the program is recognised by its number and the moment it started, so a new
program that got the same number does not count.
"""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import asdict, dataclass
from pathlib import Path

import psutil

POLL_S = 5.0
SAME_START_S = 1.0  # a program's start time, as recorded and as read again


@dataclass(frozen=True)
class Holder:
    """The job holding the engine."""

    pid: int
    started: float  # when that program started (to tell it from a later one with its number)
    folder: str  # its maps folder
    since: float  # when it took the engine

    def describe(self) -> str:
        when = time.strftime("%H:%M", time.localtime(self.since))
        return f"in {self.folder}, since {when}"


def _started(pid: int) -> float | None:
    try:
        return float(psutil.Process(pid).create_time())
    except (psutil.Error, OSError):
        return None


def holder(lock: Path) -> Holder | None:
    """The job holding the engine, or None (no lock, an unreadable one, or one left behind)."""
    try:
        raw = json.loads(lock.read_text(encoding="utf-8"))
        found = Holder(int(raw["pid"]), float(raw["started"]), str(raw["folder"]), raw["since"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if found.pid == os.getpid():
        return None  # this program does not wait for itself
    started = _started(found.pid)
    if started is None or abs(started - found.started) > SAME_START_S:
        return None
    return found


def _take(lock: Path, folder: Path) -> bool:
    me = _started(os.getpid()) or time.time()
    record = Holder(os.getpid(), me, str(folder), time.time())
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        handle = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        json.dump(asdict(record), out)
    return True


@contextmanager
def one_at_a_time(
    lock: Path,
    folder: Path,
    waiting: Callable[[Holder], None],
    should_cancel: Callable[[], bool] | None = None,
    poll_s: float | None = None,
) -> Iterator[bool]:
    """Hold the engine for the job in ``folder`` while the block runs. While another job holds
    it, wait (``waiting`` hears of it once); yields False if cancelled while waiting."""
    told = False
    while not _take(lock, folder):
        other = holder(lock)
        if other is None:  # left behind: take it over
            with suppress(OSError):
                lock.unlink()
            continue
        if not told:
            waiting(other)
            told = True
        if should_cancel is not None and should_cancel():
            yield False
            return
        time.sleep(POLL_S if poll_s is None else poll_s)
    try:
        yield True
    finally:
        with suppress(OSError):
            lock.unlink()
