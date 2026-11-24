# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which engine makes the maps, and installing Dīvi's own (so WebODM is not needed).

The install takes minutes (a 245 MB download, then ODM's setup), so it runs as a task of its
own: a page reloaded meanwhile finds it and shows its progress, as with a map-making job.
"""

from __future__ import annotations

import asyncio
import sys
import threading
from dataclasses import dataclass, field

from nicegui import background_tasks, ui

from avispria.adapters.odm_local import OdmInstall
from avispria.app import engine_setup
from avispria.app.ui.jobs import JobResult, run_job

ENGINES = {
    "auto": "Dīvi's engine when installed, else WebODM",
    "odm": "Dīvi's engine (OpenDroneMap on this computer)",
    "webodm": "WebODM",
}
WHY = (
    f"Install it once (about {engine_setup.SIZE_MB} MB, from OpenDroneMap's own release, checked "
    "before it runs) and Dīvi makes the maps by itself: WebODM does not need to be installed or "
    "running. No administrator rights are needed. Until then Dīvi uses WebODM if it is running."
)
LINUX_WHY = (
    "On Linux Dīvi's engine is OpenDroneMap's Docker image (about 3 GB, once). Docker must be "
    "installed. Until then Dīvi uses WebODM if it is running."
)


@dataclass
class Installing:
    cancel: threading.Event = field(default_factory=threading.Event)
    percent: float = 0.0
    text: str = "starting"
    task: asyncio.Task[JobResult[OdmInstall]] | None = None

    def progress(self, percent: float, text: str) -> None:  # from the worker thread
        self.percent, self.text = percent, text

    @property
    def running(self) -> bool:
        return self.task is not None and not self.task.done()


_NOW: list[Installing] = []  # one install at a time


def installing() -> Installing | None:
    return _NOW[0] if _NOW and _NOW[0].running else None


class EngineSection:
    """A panel at the top of Make maps: the engine that will be used, or the Install button."""

    def __init__(self, platform: str = sys.platform) -> None:
        self.platform = platform
        with ui.card().classes("w-full av-accent-bar").mark("engine-panel") as self.box:
            ui.label("Looking for the map-making engine...").classes("text-sm av-muted")
        ui.timer(0.05, self.look, once=True)

    async def look(self) -> None:
        busy = installing()
        if busy is not None:
            await self.follow(busy)
            return
        found = await run_job(engine_setup.installed)
        self.show(found.value)

    def show(self, odm: OdmInstall | None, problem: str = "") -> None:
        self.box.clear()
        with self.box:
            if odm is not None:
                ui.label(f"Engine: {odm.label}").classes("font-bold").mark("engine-ready")
                ui.label("Dīvi runs it directly: WebODM is not needed.").classes("text-sm av-muted")
                return
            if self.platform == "darwin":
                ui.label("Engine: WebODM").classes("font-bold")
                ui.label(engine_setup.MAC).classes("text-sm av-muted")
                return
            ui.label("Dīvi's engine is not installed yet").classes("font-bold")
            ui.label(WHY if self.platform == "win32" else LINUX_WHY).classes("text-sm")
            if problem:
                ui.label(problem).classes("text-sm av-problem-text").mark("engine-problem")
            ui.button("Install the engine", icon="download", on_click=self.install).props(
                "no-caps"
            ).mark("install-engine")

    async def install(self) -> None:
        job = Installing()
        job.task = background_tasks.create(
            run_job(engine_setup.install, job.progress, job.cancel.is_set), name="install engine"
        )
        _NOW[:] = [job]
        await self.follow(job)

    async def follow(self, job: Installing) -> None:
        self.box.clear()
        with self.box:
            ui.label("Installing Dīvi's engine").classes("font-bold")
            bar = ui.linear_progress(value=0, show_value=False).mark("engine-progress")
            text = ui.label().classes("text-sm av-muted")
            stop = ui.button("Stop", icon="stop", color="negative", on_click=job.cancel.set)
            stop.props("no-caps flat")

        def update() -> None:
            bar.set_value(job.percent / 100)
            text.set_text(f"{job.percent:.0f}%: {job.text}")

        if job.task is None:
            return
        timer = ui.timer(0.5, update)
        outcome = await asyncio.shield(job.task)  # a page that goes away must not stop it
        timer.cancel()
        self.show(outcome.value, outcome.error or "")
        if outcome.ok:
            ui.notify(
                "Dīvi's engine is installed: Make maps now runs it directly.", type="positive"
            )
