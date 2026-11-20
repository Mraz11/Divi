# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One analysis on its own page: its map, its numbers, what to check, and its files.

Every analysis page has the same layout, so a user who has learned one knows them all. Reached
from the cards on the Analyse screen (``/analyse/<key>``).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from nicegui import run, ui

from avispria.app.analysis_status import CANOPY, INVENTORY, SURFACE, Card, overview
from avispria.app.paths import provenance_file
from avispria.app.ui.after_job import AfterError, maps_folder
from avispria.app.ui.files import open_in_file_manager
from avispria.app.ui.layout import frame
from avispria.app.ui.pages.after import RunAgain
from avispria.app.ui.pages.analyse_hub import state_chip
from avispria.app.ui.pages.analysis_section import analysis_tiles
from avispria.app.ui.pages.canopy_section import canopy_tiles, crown_tiles, inventory_tiles
from avispria.app.ui.result_map import VECTORS, ResultMap
from avispria.app.ui.state import STATE
from avispria.app.ui.views import Tile, explain_issues
from avispria.app.ui.widgets import issue_cards, tile_row
from avispria.core.analysis_catalogue import BY_KEY

TILE_TITLES: dict[str, tuple[str, ...]] = {  # which tiles of the summaries each page shows
    "ground": ("Canopy height", "Ground seen", "Height model", "Doming", "Height correction"),
    "trees": ("Tree tops", "Canopy cover", "Trees outlined", "Sun during the flight"),
    "landcover": ("All green", "Sealed", "Tree canopy", "Confidence"),
    "buildings": ("Buildings",),
    "roads": ("Street trees",),
    "street_shade": ("Street shade",),
    "biomass": ("Biomass above ground", "CO2 equivalent"),
    "symptoms": ("Visible symptoms", "Dieback candidates", "Sun during the flight"),
}
FILES: dict[str, tuple[str, ...]] = {
    "ground": ("canopy/chm.tif", "odm_dem/dtm.tif", "analysis/ground_sigma.tif"),
    "trees": ("canopy/crowns.geojson", "canopy/crowns.csv", "analysis/trees.csv"),
    "landcover": ("analysis/landcover.tif", "analysis/confidence.tif"),
    "buildings": ("analysis/buildings.geojson",),
    "roads": ("analysis/roads.geojson",),
    "street_shade": ("analysis/surface_summary.json",),
    "heat": (
        "analysis/heat/heat_index.tif",
        "analysis/heat/sun_hours.tif",
        "analysis/heat/sky_view.tif",
        "analysis/heat/albedo.tif",
    ),
    "rule_3_30_300": ("analysis/surface_summary.json",),
    "biomass": ("analysis/trees.csv", "analysis/inventory_summary.json"),
    "indices": ("analysis/indices",),
    "symptoms": ("analysis/trees.csv", "canopy/crowns.geojson"),
}


def _json(path: Path) -> Mapping[str, Any]:
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, Mapping) else {}


def tiles_for(key: str, folder: Path) -> list[Tile]:
    """The number tiles of one analysis, from the summaries in ``folder``."""
    results = folder / "results"
    surface, canopy = _json(results / SURFACE), _json(results / CANOPY)
    inventory = _json(results / INVENTORY)
    canopy_record = _json(provenance_file(folder)).get("canopy") or canopy
    every = [
        *canopy_tiles(canopy_record),
        *crown_tiles(canopy),
        *analysis_tiles(surface.get("metrics") or {}),
        *(inventory_tiles(inventory) if inventory else []),
    ]
    heat = surface.get("heat") or {}
    if heat.get("made"):
        every.append(
            Tile(
                "Sun hours",
                f"{(heat.get('sun_hours_share_mean') or 0) * 100:.0f}%",
                f"mean share of 09-16 h in sun on {heat.get('day', 'the flight day')}",
            )
        )
        every.append(
            Tile(
                "Heat rank",
                f"{heat.get('index_mean_not_green') or 0:.2f} / "
                f"{heat.get('index_mean_green') or 0:.2f}",
                "mean rank, not green / green surfaces (0 to 1, relative to this map)",
            )
        )
    metrics = surface.get("metrics") or {}
    if "canopy_30_rule_met" in metrics:
        near = metrics.get("buildings_near_green_space_pct")
        every.append(
            Tile(
                "30% canopy",
                "met" if metrics["canopy_30_rule_met"] else "not met",
                f"tree canopy {metrics.get('tree_canopy_pct', 0):.0f}% of the area",
            )
        )
        every.append(
            Tile(
                "300 m to green space",
                "-" if near is None else f"{near:.0f}%",
                "of buildings within 300 m of 0.5 ha of green (only what the map shows)",
            )
        )
    wanted = {
        **TILE_TITLES,
        "heat": ("Sun hours", "Heat rank"),
        "rule_3_30_300": ("30% canopy", "300 m to green space"),
    }.get(key, ())
    return [t for t in every if t.label in wanted]


def _files(key: str, folder: Path) -> None:
    results = folder / "results"
    found = [results / rel for rel in FILES.get(key, ()) if (results / rel).exists()]
    if not found:
        return
    ui.label("Files").classes("av-group-title")
    with ui.element("div").classes("w-full av-list"):
        for path in found:
            with ui.row().classes("av-list-row w-full items-center gap-2 no-wrap"):
                ui.icon("folder" if path.is_dir() else "description").classes("av-muted")
                ui.label(path.relative_to(folder).as_posix()).classes("av-data grow break-all")
                ui.button("Show", on_click=lambda p=path: open_in_file_manager(p)).props(
                    "no-caps flat dense"
                )


def _switch(card: Card) -> None:
    switch = card.analysis.switch
    if switch is None:
        ui.label("Always made: the other analyses stand on it.").classes("text-sm av-muted")
        return

    def remember(on: bool) -> None:
        off = [k for k in STATE.analyses_off if k != switch]
        STATE.analyses_off = off if on else [*off, switch]

    ui.switch(
        "Made when the analyses run",
        value=switch not in STATE.analyses_off,
        on_change=lambda e: remember(bool(e.value)),
    ).mark("analysis-switch")


async def analysis_page(key: str) -> None:
    analysis = BY_KEY.get(key)
    with frame("Analyse"):
        with ui.row().classes("items-center gap-2"):
            ui.button(
                "All analyses", icon="arrow_back", on_click=lambda: ui.navigate.to("/analyse")
            ).props("no-caps flat dense").mark("all-analyses")
        if analysis is None:
            ui.label("There is no such analysis.").classes("av-problem-text")
            return
        try:
            folder = maps_folder(STATE.maps_folder)
        except AfterError as exc:
            ui.label(str(exc)).classes("av-problem-text").mark("analyse-problem")
            return
        found = await run.io_bound(overview, folder)
        card = next(c for c in found.cards if c.analysis.key == key)
        with ui.row().classes("items-center gap-3").mark("analysis-head"):
            ui.label(analysis.title).classes("text-xl").mark("analysis-title")
            state_chip(card.state)
        ui.label(analysis.what).classes("text-base av-muted")
        with ui.element("div").classes("w-full av-hub"):
            with ui.column().classes("av-hub-map gap-2"):
                outlines = [v for v in analysis.vectors if v in VECTORS]
                ResultMap(folder, offer=analysis.layers or ("orthophoto",), outlines=outlines)
            with ui.column().classes("av-hub-side gap-3"):
                tiles = tiles_for(key, folder)
                if tiles:
                    tile_row(tiles)
                elif card.state in ("not made", "off"):
                    ui.label(
                        "Not made yet: switch it on below and run the analyses again."
                        if card.state == "off"
                        else "Not made yet: run the analyses."
                    ).classes("font-medium")
                if card.issues:
                    issue_cards(explain_issues(list(card.issues)))
                _switch(card)
                _files(key, folder)
        RunAgain(lambda: str(folder), lambda: ui.navigate.reload(), found.profile, opened=False)
