# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The way through a project: three phases and their screens, in order, defined once.

A project goes **before the flight** (plan, send the missions to DJI Fly), **flight** (the
checklist at the site) and **after the flight** (check the photos, make maps, analyse, export,
map images, report). The top bar shows the phases; each screen shows the steps of its own phase
only. The engines behind the screens come from ``core/pipeline.py``.
"""

from __future__ import annotations

from dataclasses import dataclass

from nicegui import ui

from avispria.app.project import ProjectError, default_root
from avispria.app.ui import projects
from avispria.app.ui.progress import new_project
from avispria.core.pipeline import AFTER_FLIGHT

PHASES = {"before": "Before the flight", "flight": "Flight", "after": "After the flight"}
PHASE_WHAT = {
    "before": "Plan what to capture and put the missions into DJI Fly.",
    "flight": "At the site: check the aircraft and the missions, then fly them in DJI Fly.",
    "after": "Check the photos, make the maps, analyse them, and save what you need.",
}


@dataclass(frozen=True)
class Step:
    number: int  # the number of its engine in the pipeline
    title: str  # the screen's title
    path: str
    icon: str
    what: str  # what you do here, in one sentence
    engine: str  # key of the engine it belongs to
    phase: str  # before | flight | after


STEPS = (
    Step(
        1,
        "Plan a flight",
        "/plan",
        "edit_location_alt",
        "Choose what you want to capture, mark the place, and get missions for DJI Fly.",
        "plan",
        "before",
    ),
    Step(
        2,
        "Send to DJI Fly",
        "/phone",
        "send",
        "Put the missions into DJI Fly on your phone, over a USB cable or Wi-Fi.",
        "mission",
        "before",
    ),
    Step(
        2,
        "Fly",
        "/fly",
        "flight_takeoff",
        "Check the aircraft and the missions in DJI Fly, then fly. Nothing to do on the computer.",
        "mission",
        "flight",
    ),
    Step(
        3,
        "Check my photos",
        "/check",
        "photo_library",
        "Copy the photos to this computer and see whether they overlap enough.",
        "photos",
        "after",
    ),
    Step(
        4,
        "Make maps",
        "/process",
        "map",
        "Turn the photos into a map or a 3D model on this computer (OpenDroneMap).",
        "reconstruct",
        "after",
    ),
    Step(
        5,
        "Analyse",
        "/analyse",
        "fact_check",
        "See every analysis on a map, check it, and cut the maps to your study area.",
        "analyse",
        "after",
    ),
    Step(
        6,
        "Export",
        "/export",
        "output",
        "Save the maps and measurements as files for QGIS and other programs: one file per band.",
        "export",
        "after",
    ),
    Step(
        6,
        "Map images",
        "/figure",
        "image",
        "Make map images for papers and posters: size, resolution, legend, north arrow, scale.",
        "export",
        "after",
    ),
    Step(
        7,
        "Report",
        "/report",
        "description",
        "Make one report of the project: results with ranges, maps, methods, and how to cite.",
        "report",
        "after",
    ),
)
START = ("Home", "/")
OPTIONAL = ("/fly", "/export", "/figure")  # nothing to do here on the computer, or by choice


def ready(step: Step) -> bool:
    """Is this screen's work done, so that going on is the next thing (not a skip)?"""
    return step.path in OPTIONAL or projects.state_of(step.engine).done


def step_for(title: str) -> Step | None:
    return next((s for s in STEPS if s.title == title), None)


def nav_label(step: Step) -> str:
    return step.title


def phase_steps(phase: str, maps_only: bool = False) -> tuple[Step, ...]:
    return tuple(s for s in screens(maps_only) if s.phase == phase)


def place(step: Step, maps_only: bool = False) -> str:
    """Where a screen stands: 'Before the flight, step 1 of 2'."""
    steps = phase_steps(step.phase, maps_only)
    return f"{PHASES[step.phase]}, step {steps.index(step) + 1} of {len(steps)}"


def screens(maps_only: bool = False) -> tuple[Step, ...]:
    """The screens in order; Dīvi Maps has only those after the flight."""
    return tuple(s for s in STEPS if not maps_only or s.engine in AFTER_FLIGHT)


def first_screen(key: str) -> Step:
    return next(s for s in STEPS if s.engine == key)


def nav_items(maps_only: bool = False) -> tuple[tuple[str, str, str], ...]:
    """(label, path, key) of every tab in the top bar: Home and the three phases; Dīvi Maps,
    which is only the part after the flight, has the screens of that phase instead."""
    if maps_only:
        return tuple((s.title, s.path, s.path) for s in screens(maps_only=True))
    return (
        (*START, ""),
        *((title, phase_steps(key)[0].path, key) for key, title in PHASES.items()),
    )


def neighbours(step: Step, maps_only: bool = False) -> tuple[Step | None, Step | None]:
    """The screen before and the screen after this one."""
    order = screens(maps_only)
    at = order.index(step)
    return (order[at - 1] if at > 0 else None, order[at + 1] if at + 1 < len(order) else None)


def _go(
    step: Step,
    forward: bool,
    marker: str,
    solid: bool = False,
    done: bool = True,
    here: Step | None = None,
) -> None:
    """A button to the screen before or after. Forward from a screen whose work is not done
    yet: a quiet 'Skip to', so the way on is not mistaken for the next thing to do."""
    props = "no-caps" + ("" if solid and done else " outline" if done else " flat")
    if forward:
        word = "Next" if done else "Skip to"
        button = ui.button(f"{word}: {nav_label(step)}").props(f"{props} icon-right=arrow_forward")
        if not done and here is not None:
            with button:
                tip = ui.tooltip("This step is not done yet. You can come back to it.")

            def turn() -> None:  # the work is done on this screen: going on is next now
                if ready(here):
                    button.set_text(f"Next: {nav_label(step)}")
                    button.props(remove="flat").props("" if solid else "outline")
                    tip.delete()
                    timer.deactivate()

            timer = ui.timer(1.0, turn)
    else:
        button = ui.button(f"Back: {nav_label(step)}", icon="arrow_back").props(props)
    button.on_click(lambda: ui.navigate.to(step.path))
    button.mark(marker)


def phase_bar(step: Step, maps_only: bool = False) -> None:
    """The steps of this screen's phase, and only those: done, here, or still to do."""
    steps = phase_steps(step.phase, maps_only)
    if len(steps) < 2:
        return
    done = {s.spec.key for s in projects.states() if s.done}
    with (
        ui.element("nav")
        .classes("w-full av-phase-steps")
        .props(f'aria-label="Steps {PHASES[step.phase].lower()}"')
        .mark("phase-steps")
    ):
        for n, other in enumerate(steps, start=1):
            here = other is step
            finished = other.engine in done and other.path != "/fly"
            link = ui.link(f"{n}. {other.title}", other.path).classes(
                "av-phase-step"
                + (" av-phase-step-here" if here else "")
                + (" av-phase-step-done" if finished else "")
            )
            link.mark(f"phase-step-{other.path.strip('/')}")
            if here:
                link.props('aria-current="step"')


def journey_bar(step: Step, maps_only: bool = False, title: str = "") -> None:
    """The page head: 'Before the flight, step 2 of 2', the screen title, what you do here,
    where it stands, back and next."""
    state = projects.state_of(step.engine)
    phase_bar(step, maps_only)
    with (
        ui.element("section").classes("w-full av-pagehead").mark("journey-bar"),
        ui.row().classes("w-full items-end gap-4 no-wrap av-pagehead-row"),
    ):
        with ui.column().classes("gap-1 grow min-w-0"):
            with ui.row().classes("items-center gap-2"):
                ui.label(place(step, maps_only)).classes("av-step").mark("step-badge")
                ui.chip(
                    state.label,
                    icon="check_circle" if state.done else "radio_button_unchecked",
                    color="positive" if state.done else "grey-5",
                ).props("dense").classes("q-ml-sm").mark("step-status")
            if title:
                ui.label(title).classes("av-title")
            ui.label(step.what).classes("text-base")
            ui.label(state.detail).classes("text-sm av-muted").mark("step-detail")
        before, after = neighbours(step, maps_only)
        with ui.row().classes("gap-2 items-center no-wrap av-pagehead-moves").mark("journey-moves"):
            if before is not None:
                _go(before, False, "back-button")
            ui.space()
            if after is not None:
                _go(after, True, "forward-button", done=ready(step), here=step)


def next_step_card(step: Step, maps_only: bool = False) -> None:
    """At the foot of a screen: back, and where to go once this one is done."""
    before, after = neighbours(step, maps_only)
    with (
        ui.element("section").classes("w-full av-pagefoot").mark("next-step"),
        ui.row().classes("w-full items-center gap-4 av-pagehead-row no-wrap"),
    ):
        with ui.column().classes("gap-0 grow min-w-0"):
            if after is not None:
                ui.label("When you are done here").classes("font-bold")
                ui.label(after.what).classes("text-sm av-muted")
            else:
                ui.label("That is the whole journey").classes("font-bold")
                ui.label(
                    "Open the maps folder to see your maps, measurements and the report. To "
                    "fly somewhere else, start a new project: nothing is deleted."
                ).classes("text-sm av-muted")
        with ui.row().classes("gap-2 items-center no-wrap av-pagehead-moves"):
            if before is not None:
                _go(before, False, "back-step-button")
            if after is not None:
                _go(after, True, "next-step-button", solid=True, done=ready(step), here=step)
            elif not maps_only:
                ui.button("Start a new project", icon="replay", on_click=ask_new_project).props(
                    "no-caps color=primary"
                ).mark("next-step-button")


def ask_new_project() -> None:
    with ui.dialog() as dialog, ui.card().classes("gap-3").mark("new-project-dialog"):
        ui.label("Start a new project?").classes("text-lg font-bold")
        ui.label(
            "The steps start again. Nothing is deleted: this project's missions, photos and "
            "maps stay where they are. Your sample mission and phone set-up are kept."
        )
        name = (
            ui.input("Name of the new project (optional)", placeholder="Sal forest, block A")
            .classes("w-full")
            .mark("new-project-name")
        )
        ui.label(
            f"With a name, the project gets its own folder in {default_root()} and "
            "stays in the list on the Start page. Without one, only the steps start again."
        ).classes("text-sm av-muted")
        with ui.row().classes("justify-end w-full"):
            ui.button("Cancel", on_click=dialog.close).props("flat no-caps")

            def confirm() -> None:
                wanted = (name.value or "").strip()
                try:
                    if wanted:
                        projects.start_project(wanted)
                    else:
                        new_project()
                except ProjectError as exc:
                    ui.notify(str(exc), type="negative")
                    return
                dialog.close()
                ui.navigate.to("/")

            ui.button("Start a new project", on_click=confirm).props("no-caps").mark(
                "new-project-confirm"
            )
    dialog.open()
