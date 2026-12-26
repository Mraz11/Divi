# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Step 5, Analyse: everything measured from the maps, in one place.

A map of the results beside the list of what to check first and one card per analysis
(grouped as foundations, cover, climate, carbon and plant health), each with its state, its
headline number and a way in. Below: the tools (cut the maps to the study area, run the
analyses again) and where the results go next (export, map images, report).
"""

from __future__ import annotations

from pathlib import Path

from nicegui import run, ui

from avispria.app.analysis_status import Card, Overview, overview
from avispria.app.clip_workflow import is_cut
from avispria.app.ui.after_job import AfterError, maps_folder
from avispria.app.ui.explain import explain
from avispria.app.ui.layout import frame
from avispria.app.ui.pages.accuracy_card import AccuracyCard
from avispria.app.ui.pages.after import Done, RunAgain, StudyArea
from avispria.app.ui.pages.carry_over import CarryOver
from avispria.app.ui.pages.change_card import ChangeCard
from avispria.app.ui.pages.checked_card import CheckedAreas
from avispria.app.ui.result_map import ResultMap
from avispria.app.ui.state import STATE
from avispria.app.ui.widgets import PathField
from avispria.core.analysis_catalogue import GROUPS, STATES
from avispria.core.profiles import known, profile

FOLDER_HINT = "The folder that 'Make maps' saved to. It has a 'results' folder inside."
CHIP = {  # state -> (icon, colour)
    "ready": ("check_circle", "positive"),
    "check": ("error_outline", "warning"),
    "out of date": ("update", "warning"),
    "waiting": ("update", "warning"),
    "edited": ("edit", "positive"),
    "not made": ("radio_button_unchecked", "grey-5"),
    "off": ("block", "grey-5"),
}
FIRST_LAYERS = ("landcover", "chm", "orthophoto")


def state_chip(state: str) -> None:
    icon, colour = CHIP.get(state, ("info", "grey-5"))
    ui.chip(STATES.get(state, state), icon=icon, color=colour).props("dense outline").mark(
        "card-state"
    )


def summary_line(found: Overview) -> str:
    parts = []
    if found.area_ha is not None:
        parts.append(f"{found.area_ha:.2f} ha")
    if found.gsd_cm is not None:
        parts.append(f"{found.gsd_cm:.1f} cm per pixel")
    if found.flown:
        parts.append(f"flown {found.flown}")
    if found.sun_deg is not None:
        parts.append(f"sun {found.sun_deg:.0f} degrees up")
    if found.profile:
        what = profile(found.profile).title.lower() if known(found.profile) else found.profile
        parts.append(f"analysed for: {what}")
    return "; ".join(parts)


def _card(card: Card) -> None:
    a = card.analysis
    with (
        ui.element("div").classes(f"av-acard av-acard-{card.state.replace(' ', '-')}"),
        ui.row().classes("w-full items-center gap-3 no-wrap").mark(f"card-{a.key}"),
    ):
        with ui.column().classes("gap-0 grow min-w-0"):
            with ui.row().classes("items-center gap-2"):
                ui.label(a.title).classes("font-bold")
                state_chip(card.state)
            if card.number:
                with ui.row().classes("items-baseline gap-2 no-wrap"):
                    ui.label(card.number).classes("av-acard-number")
                    ui.label(card.label).classes("text-sm av-muted")
            else:
                ui.label(a.what).classes("text-sm av-muted")
        ui.button("Open", on_click=lambda k=a.key: ui.navigate.to(f"/analyse/{k}")).props(
            "no-caps outline"
        ).mark(f"open-{a.key}")


def _check_first(found: Overview) -> None:
    with ui.element("div").classes("w-full av-list").mark("check-first"):
        with ui.row().classes("av-list-row w-full items-center gap-2"):
            ui.label("Check first").classes("font-bold")
            if not found.check_first:
                ui.label("nothing stands out").classes("text-sm av-muted")
        for issue, key in found.check_first:
            title = explain(issue.code).title
            with ui.row().classes("av-list-row w-full items-start gap-2 no-wrap"):
                ui.icon("error" if issue.level == "error" else "warning").classes(
                    "text-warning q-mt-xs"
                )
                with ui.column().classes("gap-0 grow min-w-0"):
                    ui.label(title if title != "Notice" else issue.code).classes("font-medium")
                    ui.label(issue.message).classes("text-sm av-muted")
                ui.button("Look", on_click=lambda k=key: ui.navigate.to(f"/analyse/{k}")).props(
                    "no-caps flat dense"
                ).mark(f"look-{key}")


def _cards(found: Overview) -> None:
    for group in GROUPS:
        cards = [c for c in found.cards if c.analysis.group == group]
        if not cards:
            continue
        ui.label(group).classes("av-group-title")
        with ui.element("div").classes("w-full av-list"):
            for card in cards:
                _card(card)


async def analyse_page() -> None:
    with frame("Analyse"):
        folder = PathField(
            "Maps folder",
            value=STATE.maps_folder,
            marker="analyse-folder",
            remembered=True,
            hint=FOLDER_HINT,
            on_change=lambda: body.refresh(),
        )

        @ui.refreshable
        async def body() -> None:
            try:
                found_folder = maps_folder(folder.value)
            except AfterError as exc:
                ui.label(str(exc)).classes("av-problem-text").mark("analyse-problem")
                return
            STATE.maps_folder = str(found_folder)
            found = await run.io_bound(overview, found_folder)
            await _hub(found_folder, found, folder, body.refresh)

        await body()


async def _hub(folder: Path, found: Overview, field: PathField, refresh: Done) -> None:
    ui.label(summary_line(found)).classes("text-sm av-muted").mark("analyse-summary")
    if not found.made:
        ui.label(
            "These maps have not been analysed yet. Run the analyses below: it takes a minute "
            "or two for a few hectares."
        ).classes("font-medium").mark("analyse-not-made")
    with ui.element("div").classes("w-full av-hub"):
        with ui.column().classes("av-hub-map gap-2"):
            shown = ("crowns", "checked") if found.made else ("checked",)
            ResultMap(folder, offer=FIRST_LAYERS, outlines=shown)
        with ui.column().classes("av-hub-side gap-3"):
            _check_first(found)
            _cards(found)
    ui.label("Tools").classes("av-group-title")
    StudyArea(lambda: field.value, refresh, is_cut(folder / "results"))
    RunAgain(lambda: field.value, refresh, opened=not found.made)
    CarryOver(lambda: field.value, refresh)
    CheckedAreas(lambda: field.value, refresh)
    ChangeCard(lambda: field.value, refresh)
    AccuracyCard(lambda: field.value, refresh)
    ui.label("Use the results").classes("av-group-title")
    with ui.row().classes("gap-2"):
        for title, icon, path in (
            ("Export for QGIS", "output", "/export"),
            ("Map images", "image", "/figure"),
            ("Report", "description", "/report"),
        ):
            ui.button(title, icon=icon, on_click=lambda p=path: ui.navigate.to(p)).props(
                "no-caps outline"
            )
