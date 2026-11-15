# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The map-making job that is running, kept apart from the screen that started it.

A browser tab that sleeps (minimised for a while, or the computer slept) loses its connection,
and when it comes back the page is built anew. The job goes on in the background all the same,
so the new page must find it, show its progress so far and keep following it; and Start must not
send the same photos a second time while it runs.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Coroutine
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from avispria.app.ui.jobs import JobEvent, JobResult, QueueReporter


@dataclass
class LiveJob:
    out_dir: Path
    reporter: QueueReporter
    cancel: threading.Event
    task: asyncio.Task[JobResult[Any]]
    events: list[JobEvent] = field(default_factory=list)  # everything reported so far

    def pull(self) -> list[JobEvent]:
        """All events so far: a page that opens late replays them from the start."""
        self.events.extend(self.reporter.drain())
        return self.events

    @property
    def running(self) -> bool:
        return not self.task.done()


_LIVE: list[LiveJob] = []  # one map-making job at a time: WebODM's engine runs one anyway


def running() -> LiveJob | None:
    return _LIVE[0] if _LIVE and _LIVE[0].running else None


def start(
    out_dir: Path,
    reporter: QueueReporter,
    cancel: threading.Event,
    work: Coroutine[Any, Any, JobResult[Any]],
) -> LiveJob:
    """Run ``work`` as a task of its own, so closing the page that started it does not stop it."""
    from nicegui import background_tasks

    job = LiveJob(out_dir, reporter, cancel, background_tasks.create(work, name="make maps"))
    _LIVE[:] = [job]
    return job


def busy_text(job: LiveJob) -> str:
    return (
        f"Dīvi is already making maps into {job.out_dir}. Its progress is shown here; wait for "
        "it to finish, or press Cancel to stop it before you start again."
    )
