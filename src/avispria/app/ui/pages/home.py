# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Start screen: what the program does, what your computer can do, and where to go."""

from __future__ import annotations

from pathlib import Path

from nicegui import ui

from avispria.app.doctor import run_doctor
from avispria.app.ui import projects
from avispria.app.ui.jobs import run_job
from avispria.app.ui.journey import STEPS, nav_label
from avispria.app.ui.layout import BRAND, PURPOSE, TAGLINE, frame, logo
from avispria.app.ui.pages.project_panel import ProjectPanel
from avispria.app.ui.pages.sample_panel import SamplePanel
from avispria.app.ui.progress import current_progress, next_action
from avispria.app.ui.views import system_rows
from avispria.app.ui.widgets import status_rows
from avispria.core.pipeline import TOTAL, diagram


async def home_page() -> None:
    with frame("Start", heading=False):
        with ui.row().classes("w-full items-center gap-3 no-wrap av-pagehead"):
            logo("av-hero-logo")
            with ui.column().classes("gap-0"):
                ui.label(f"Welcome to {BRAND}").classes("av-title")
                ui.label(f"{TAGLINE} {PURPOSE}").classes("av-muted")
        ui.label(
            "Plan drone flights, check your photos and turn them into maps, all on your own "
            "computer. Nothing is sent anywhere unless you ask: the map background and the place "
            "search in the map contact OpenStreetMap, only when you use them."
        ).classes("text-sm")
        ProjectPanel()
        next_box = ui.column().classes("w-full gap-2").mark("next-action-box")

        def show_next() -> None:
            """The one thing to do now, worked out from what is already done."""
            next_box.clear()
            action = next_action(current_progress())
            with next_box, ui.card().classes("w-full av-note-info").mark("next-action"):
                ui.label("Your next step").classes("text-sm font-bold av-muted")
                ui.label(action.title).classes("text-xl font-bold").mark("next-action-title")
                ui.label(action.text).classes("text-sm")
                if action.step == 0:  # the set-up is done right here: no trip to another screen
                    SamplePanel(on_found=lambda _path: show_next())
                else:
                    ui.button(
                        action.button,
                        icon="arrow_forward",
                        on_click=lambda: ui.navigate.to(action.path),
                    ).props("no-caps color=primary").mark("next-action-button")

        show_next()
        ui.label(f"A project has {TOTAL} steps. Do them in this order.").classes(
            "text-lg font-bold q-mt-sm"
        )
        ui.label(f"One pipeline: {diagram()}.").classes("text-sm av-muted")
        action = next_action(current_progress())
        target = "" if action.step > TOTAL else (action.path or "/plan")
        first = action.step <= 1 and current_progress().planned == 0
        states = {s.spec.key: s for s in projects.states()}
        with ui.element("div").classes("w-full av-list").mark("step-list"):
            for step in STEPS:
                here = step.path == target
                state = states[step.engine]
                done = states["photos"].done if step.path == "/fly" else state.done
                with (
                    ui.row()
                    .classes("w-full items-center gap-3 no-wrap av-list-row")
                    .classes("av-note-info" if here else "")
                    .mark(f"step-{step.path.strip('/')}")
                ):
                    ui.label(str(step.number)).classes("av-list-num")
                    ui.icon("check_circle" if done else step.icon).classes(
                        "text-xl " + ("text-positive" if done else "av-muted")
                    )
                    with ui.column().classes("gap-0 grow min-w-0"):
                        with ui.row().classes("items-center gap-2"):
                            ui.label(step.title).classes("font-bold")
                            if done:
                                ui.badge("Done").props("color=positive")
                            elif here:
                                ui.badge("Start here" if first else "Do this next").props(
                                    "color=primary"
                                )
                            elif state.status == "partial":
                                ui.badge("Started").props("outline")
                        ui.label(step.what).classes("text-sm av-muted")
                    ui.button(
                        "Open" if not here else f"Go: {nav_label(step)}",
                        on_click=lambda t=step.path: ui.navigate.to(t),
                    ).props("no-caps" + ("" if here else " outline")).mark(
                        f"open-{step.path.strip('/')}"
                    )
        with ui.card().classes("w-full"):
            with ui.row().classes("w-full items-center justify-between"):
                ui.label("Your computer").classes("text-lg font-bold")
                again = (
                    ui.button("Check again", icon="refresh")
                    .props("flat no-caps")
                    .mark("check-again")
                )
            box = ui.column().classes("w-full")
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
