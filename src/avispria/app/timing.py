# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How long things take, so slowness is measured before it is fixed.

Off unless the environment variable ``DIVI_TIMING`` is ``1``. Then every timed step adds a line
to ``timing.log`` in Dīvi's own folder (``~/Divi``): the time, what was timed, milliseconds,
and a detail. Nothing is sent anywhere. To time a session on Windows (PowerShell)::

    $env:DIVI_TIMING = "1"; uv run divi ui
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import wraps
from pathlib import Path

from avispria.app.paths import app_home

_LOCK = threading.Lock()


def enabled() -> bool:
    return os.environ.get("DIVI_TIMING") == "1"


def log_file() -> Path:
    return app_home() / "timing.log"


def record(what: str, ms: float, detail: str = "") -> None:
    if not enabled():
        return
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}\t{what}\t{ms:.0f}\t{detail}\n"
    try:
        with _LOCK:
            path = log_file()
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(line)
    except OSError:
        pass  # measuring must never stop the work


@contextmanager
def timed(what: str, detail: str = "") -> Iterator[None]:
    """``with timed("analysis: land cover"):`` the step, logged when timing is on."""
    if not enabled():
        yield
        return
    start = time.perf_counter()
    try:
        yield
    finally:
        record(what, (time.perf_counter() - start) * 1000, detail)


def timed_call[**P, R](what: str) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """A decorator: every call of the function is timed as ``what``."""

    def wrap(fn: Callable[P, R]) -> Callable[P, R]:
        @wraps(fn)
        def inner(*args: P.args, **kwargs: P.kwargs) -> R:
            with timed(what):
                return fn(*args, **kwargs)

        return inner

    return wrap


def summary(lines: list[str]) -> dict[str, tuple[int, float, float]]:
    """For each step: (times, median ms, longest ms), from lines of the log."""
    found: dict[str, list[float]] = {}
    for line in lines:
        parts = line.rstrip("\n").split("\t")
        if len(parts) >= 3:
            try:
                found.setdefault(parts[1], []).append(float(parts[2]))
            except ValueError:
                continue
    out: dict[str, tuple[int, float, float]] = {}
    for what, values in found.items():
        ordered = sorted(values)
        out[what] = (len(ordered), ordered[len(ordered) // 2], ordered[-1])
    return out


def describe(path: Path | None = None) -> list[str]:
    """The log as a table, slowest first: what ``divi timing`` prints."""
    path = path or log_file()
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return [f"No timing log at {path}. Start Dīvi with DIVI_TIMING=1 first."]
    rows = sorted(summary(lines).items(), key=lambda kv: -kv[1][2])
    out = [f"{'step':<44} {'times':>6} {'median ms':>10} {'longest ms':>11}"]
    out += [f"{what[:44]:<44} {n:>6} {med:>10.0f} {top:>11.0f}" for what, (n, med, top) in rows]
    return out
