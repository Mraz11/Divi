# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Set up, once: the phone with DJI Fly (the sample mission Dīvi copies the format of), and
what this computer can do, the map-making engine included."""

from __future__ import annotations

from pathlib import Path

from nicegui import ui

from avispria.app.doctor import run_doctor
from avispria.app.ui.jobs import run_job
from avispria.app.ui.layout import frame
from avispria.app.ui.pages.sample_panel import SamplePanel
from avispria.app.ui.state import STATE
from avispria.app.ui.views import system_rows
from avispria.app.ui.widgets import status_rows


async def setup_page() -> None:
    with frame("Set up"):
        ui.label(
            "Do this once. Dīvi remembers it for every project; come back here when you change "
            "phone, drone or computer."
        ).classes("text-sm")
        with ui.card().classes("w-full gap-2").mark("setup-phone"):
            ui.label("Your phone and DJI Fly").classes("text-lg font-bold")
            SamplePanel(on_found=lambda _path: ready.set_visibility(True))
            with ui.row().classes("items-center gap-2") as ready:
                ui.label("Set up is done: you can plan your first flight.").classes("text-sm")
                ui.button("Plan a flight", icon="arrow_forward",
                          on_click=lambda: ui.navigate.to("/plan")).props(
                    "no-caps color=primary"
                ).mark("setup-done-plan")  # fmt: skip
            ready.set_visibility(bool(STATE.sample_mission))
        with ui.card().classes("w-full"):
            with ui.row().classes("w-full items-center justify-between"):
                ui.label("Your computer").classes("text-lg font-bold")
                again = (
                    ui.button("Check again", icon="refresh")
                    .props("flat no-caps")
                    .mark("check-again")
                )
            box = ui.column().classes("w-full")
            ui.button("Install the map-making engine on Make maps", icon="map",
                      on_click=lambda: ui.navigate.to("/process")).props(
                "no-caps flat"
            ).mark("setup-go-engine")  # fmt: skip
        with ui.card().classes("w-full av-note-caution"):
            ui.label("Before you fly").classes("font-bold")
            ui.label(
                "Plans and checks are aids, not guarantees. This early version has not been "
                "flown yet: try a small test area in open, flat terrain first, keep the drone "
                "in sight, and follow the rules that apply where you fly."
            ).classes("text-sm")

    async def check() -> None:
        again.disable()
        box.clear()
        with box:
            ui.spinner()
            ui.label("Checking your computer...")
        result = await run_job(run_doctor, Path.home())
        box.clear()
        with box:
            if result.ok and result.value is not None:
                status_rows(system_rows(result.value))
            else:
                ui.label(f"Could not check this computer: {result.error}").classes(
                    "av-problem-text"
                )
        again.enable()

    again.on_click(check)
    await ui.context.client.connected()
    await check()
