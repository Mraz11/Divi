# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The tools of the Analyse screen: cut the maps to a study area, and run the analyses again.

'Make maps' runs the analyses once by itself. Run them again after cutting the maps, with a
better ground model, with trees measured on the ground, or with other analyses switched on.
The photos are not stitched again.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import replace

from nicegui import ui

from avispria.app.ui.after_job import AfterError, maps_folder, run_cut, run_measure, undo_cut
from avispria.app.ui.jobs import run_job
from avispria.app.ui.pages.analysis_switches import SwitchSection
from avispria.app.ui.pages.plan_form_parts import select_fit
from avispria.app.ui.pages.process_trees import ClipSection, TreeSection
from avispria.core.profiles import PROFILES

WHAT = "What did you map? (decides what is measured)"
Done = Callable[[], Awaitable[None] | None]


def _problem(box: ui.column, text: str) -> None:
    box.clear()
    with box:
        ui.label(text).classes("av-problem-text font-medium").mark("after-problem")


def _busy(box: ui.column, text: str) -> None:
    box.clear()
    with box, ui.row().classes("items-center gap-2"):
        ui.spinner(size="md")
        ui.label(text)


async def _after(done: Done) -> None:
    result = done()
    if result is not None:
        await result


class StudyArea:
    """Cut the orthophoto and the surface and ground models to the study area, or undo it."""

    def __init__(self, folder: Callable[[], str], done: Done, cut: bool) -> None:
        self.folder, self.done = folder, done
        with (
            ui.expansion(
                "Study area: the maps are cut" if cut else "Study area: cut the maps",
                icon="crop",
            )
            .classes("w-full border")
            .mark("study-area"),
            ui.column().classes("w-full gap-2 p-2"),
        ):
            ui.label(
                "Cut the orthophoto and the surface and ground models to your study area, so "
                "every number is about that area only. The uncut maps are kept beside them "
                "(*.full.tif) and the cut can be undone. Run the analyses again afterwards."
            ).classes("text-sm")
            self.part = ClipSection(opened=True)
            with ui.row().classes("gap-2 items-center"):
                self.cut_button = ui.button("Cut the maps", icon="crop", on_click=self.cut)
                self.cut_button.props("no-caps").mark("cut-button")
                ui.button("Undo the cut", icon="undo", on_click=self.undo).props(
                    "no-caps outline"
                ).mark("uncut-button")
            self.box = ui.column().classes("w-full gap-2").mark("cut-result")

    async def cut(self) -> None:
        file, buffer_m = self.part.values()
        _busy(self.box, "Cutting the maps...")
        self.cut_button.disable()
        outcome = await run_job(run_cut, self.folder(), file, buffer_m)
        self.cut_button.enable()
        if not outcome.ok or outcome.value is None:
            _problem(self.box, outcome.error or "The maps were not cut.")
            return
        done = outcome.value
        size = "" if done.area_m2 is None else f" ({done.area_m2 / 10_000:.2f} ha)"
        with self.box:
            ui.notify(
                f"Cut{size}: {', '.join(p.name for p in done.cut)}. The analyses are now out of "
                "date: run them again for this area.",
                type="positive",
                multi_line=True,
            )
        await _after(self.done)

    async def undo(self) -> None:
        outcome = await run_job(undo_cut, self.folder())
        if not outcome.ok or outcome.value is None:
            _problem(self.box, outcome.error or "Nothing was undone.")
            return
        names = ", ".join(p.name for p in outcome.value)
        with self.box:
            ui.notify(f"The uncut maps are back: {names}.", type="positive")
        await _after(self.done)


class RunAgain:
    """Run the analyses again on the maps that are there, with the chosen settings."""

    def __init__(self, folder: Callable[[], str], done: Done, profile: str, opened: bool) -> None:
        self.folder, self.done = folder, done
        with (
            ui.expansion("Run the analyses again", icon="refresh", value=opened)
            .classes("w-full border")
            .mark("run-again"),
            ui.column().classes("w-full gap-3 p-2"),
        ):
            ui.label(
                "After cutting the maps, with a better ground model, with trees measured on the "
                "ground, or with other analyses switched on. The photos are not stitched again."
            ).classes("text-sm")
            self.mapped = (
                ui.select(
                    {name: p.title for name, p in PROFILES.items()},
                    value=profile if profile in PROFILES else "forest",
                    label=WHAT,
                )
                .classes("w-80")
                .mark("measure-profile")
            )
            select_fit(self.mapped, WHAT)
            self.switches = SwitchSection()
            self.trees = TreeSection()
            self.button = ui.button("Run the analyses", icon="play_arrow", on_click=self.run)
            self.button.props("no-caps").mark("measure-button")
            self.box = ui.column().classes("w-full gap-2").mark("measure-result")

    async def run(self) -> None:
        try:
            maps_folder(self.folder())
        except AfterError as exc:
            _problem(self.box, str(exc))
            return
        _busy(self.box, "Running the analyses... a large map takes a few minutes.")
        self.button.disable()
        inputs = replace(self.trees.inputs(), off=self.switches.off())
        outcome = await run_job(run_measure, self.folder(), str(self.mapped.value), inputs)
        self.button.enable()
        if not outcome.ok or outcome.value is None:
            _problem(self.box, outcome.error or "Nothing was measured.")
            return
        self.box.clear()
        with self.box:
            ui.notify("The analyses are done.", type="positive")
        await _after(self.done)
