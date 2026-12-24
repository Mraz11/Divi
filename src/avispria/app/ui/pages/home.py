# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Home: where a person goes from. Continue the project in hand, start a new one or open
another, and see the three phases of a project. The one-time set-up has a page of its own."""

from __future__ import annotations

from nicegui import ui

from avispria.app.ui import projects
from avispria.app.ui.journey import PHASE_WHAT, PHASES, phase_steps
from avispria.app.ui.layout import BRAND, PURPOSE, TAGLINE, frame, logo
from avispria.app.ui.pages.project_panel import ProjectPanel
from avispria.app.ui.progress import current_progress, next_action
from avispria.app.ui.state import STATE
from avispria.core.pipeline import TOTAL


def _continue_card() -> None:
    """The one thing to do now, worked out from what is already done."""
    progress = current_progress()
    action = next_action(progress)
    project = projects.current()
    started = project is not None or action.step > 1
    with ui.card().classes("w-full av-note-info").mark("next-action"):
        if action.step == 0:
            ui.label("Before your first project").classes("text-sm font-bold av-muted")
        elif started:
            name = project.name if project is not None else "your project"
            ui.label(f"Continue {name}").classes("text-sm font-bold av-muted").mark("continue")
        else:
            ui.label("Your first project").classes("text-sm font-bold av-muted")
        ui.label(action.title).classes("text-xl font-bold").mark("next-action-title")
        ui.label(action.text).classes("text-sm")
        if action.path:
            ui.button(
                action.button, icon="arrow_forward", on_click=lambda: ui.navigate.to(action.path)
            ).props("no-caps color=primary").mark("next-action-button")


def _phases() -> None:
    """The three phases of a project, each with its own steps, where each stands."""
    done = {s.spec.key for s in projects.states() if s.done}
    photos = "photos" in done
    target = next_action(current_progress()).path
    with ui.row().classes("w-full gap-4 items-stretch av-phases").mark("phases"):
        for key, title in PHASES.items():
            steps = phase_steps(key)
            with ui.card().classes("av-phase-card gap-2").mark(f"phase-{key}"):
                ui.label(title).classes("text-lg font-bold")
                ui.label(PHASE_WHAT[key]).classes("text-sm av-muted")
                for n, step in enumerate(steps, start=1):
                    finished = photos if step.path == "/fly" else step.engine in done
                    here = step.path == target
                    with (
                        ui.row()
                        .classes("w-full items-center gap-2 no-wrap av-phase-row")
                        .classes("av-note-info" if here else "")
                        .classes("av-phase-row-done" if finished else "")
                        .mark(f"step-{step.path.strip('/')}")
                    ):
                        ui.icon("check_circle" if finished else step.icon).classes(
                            "text-lg " + ("text-positive" if finished else "av-muted")
                        )
                        label = f"{n}. {step.title}" if len(steps) > 1 else step.title
                        ui.link(label, step.path).classes("grow").mark(
                            f"open-{step.path.strip('/')}"
                        )
                        if here:
                            ui.badge("Next").props("color=primary")
                ui.space()
                ui.button(
                    f"Open: {title}", on_click=lambda t=steps[0].path: ui.navigate.to(t)
                ).props("no-caps outline").mark(f"open-phase-{key}")


def _setup_card() -> None:
    ready = bool(STATE.sample_mission)
    with (
        ui.card().classes("w-full").mark("setup-card"),
        ui.row().classes("w-full items-center justify-between gap-2"),
    ):
        with ui.column().classes("gap-0"):
            ui.label("Set up (once)").classes("text-lg font-bold")
            ui.label(
                "Your computer, the map-making engine, and your phone with DJI Fly. "
                + ("The sample mission is in place." if ready else "No sample mission yet.")
            ).classes("text-sm av-muted")
        ui.button("Open set up", icon="tune",
                  on_click=lambda: ui.navigate.to("/setup")).props(
            "no-caps " + ("outline" if ready else "color=primary")
        ).mark("open-setup")  # fmt: skip


async def home_page() -> None:
    with frame("Home", heading=False):
        with ui.row().classes("w-full items-center gap-3 no-wrap av-pagehead"):
            logo("av-hero-logo")
            with ui.column().classes("gap-0"):
                ui.label(f"Welcome to {BRAND}").classes("av-title")
                ui.label(f"{TAGLINE} {PURPOSE}").classes("av-muted")
        _continue_card()
        ProjectPanel()
        ui.label(f"A project goes in three phases ({TOTAL} steps)").classes(
            "text-lg font-bold q-mt-sm"
        )
        _phases()
        _setup_card()
        ui.label(
            "Your photos and maps stay on this computer. Nothing is sent anywhere unless you ask: "
            "the map background and the place search in the map contact OpenStreetMap, only when "
            "you use them."
        ).classes("text-xs av-muted")
