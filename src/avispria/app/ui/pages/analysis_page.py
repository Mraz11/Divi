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

from avispria.app import edits
from avispria.app.analysis_status import CANOPY, INVENTORY, SURFACE, Card, overview
from avispria.app.paths import provenance_file
from avispria.app.ui.after_job import AfterError, apply_edits, maps_folder
from avispria.app.ui.files import open_in_file_manager
from avispria.app.ui.jobs import run_job
from avispria.app.ui.layout import frame
from avispria.app.ui.pages.after import RunAgain
from avispria.app.ui.pages.analyse_hub import state_chip
from avispria.app.ui.pages.analysis_section import (
    analysis_tiles,
    farm_tiles,
    field_tiles,
    floor_tile,
    town_tiles,
    water_tiles,
)
from avispria.app.ui.pages.bare_soil_card import BareSoilCard
from avispria.app.ui.pages.canopy_section import canopy_tiles, crown_tiles, inventory_tiles
from avispria.app.ui.pages.drawn_editors import AREA_DRAW, FieldEditor, ZoneEditor
from avispria.app.ui.pages.ground_editor import DRAW, GroundEditor
from avispria.app.ui.pages.index_guide import index_guide
from avispria.app.ui.pages.landcover_editor import LandCoverEditor
from avispria.app.ui.pages.map_editor import MapEditor
from avispria.app.ui.pages.rule_editors import RULE_DRAW, RuleEditor, SymptomEditor
from avispria.app.ui.pages.surface_editors import (
    BUILDING_DRAW,
    ROAD_DRAW,
    BuildingEditor,
    RoadEditor,
)
from avispria.app.ui.pages.tree_editor import TreeEditor
from avispria.app.ui.result_map import VECTORS, ResultMap
from avispria.app.ui.state import STATE
from avispria.app.ui.views import Tile, explain_issues
from avispria.app.ui.widgets import issue_cards, tile_row
from avispria.core.analysis_catalogue import BY_KEY

TREE_PAGES = ("trees", "biomass")  # pages where the trees can be corrected
EDITORS: dict[str, tuple[type[MapEditor], dict[str, Any] | None]] = {
    "fields": (FieldEditor, AREA_DRAW),
    "zones": (ZoneEditor, AREA_DRAW),
    "buildings": (BuildingEditor, BUILDING_DRAW),
    "roads": (RoadEditor, ROAD_DRAW),
    "rule_3_30_300": (RuleEditor, RULE_DRAW),
    "symptoms": (SymptomEditor, None),
}
TILE_TITLES: dict[str, tuple[str, ...]] = {  # which tiles of the summaries each page shows
    "ground": ("Canopy height", "Ground seen", "Height model", "Doming", "Height correction"),
    "trees": ("Trees", "Canopy cover", "Trees outlined", "Sun during the flight"),
    "fields": (
        "Green crop",
        "In flower",
        "Bare or ploughed",
        "Water",
        "Trees in the fields",
        "Crop height",
        "Crop height from",
        "Fields",
        "Field states",
        "Weak patches",
    ),
    "zones": (
        "Tree canopy",
        "All green",
        "Sealed",
        "Buildings",
        "Places to plant",
        "Zones",
        "Zones at 30% canopy",
    ),
    "water": (
        "Water bodies",
        "Open water",
        "Floating plants",
        "Chars",
        "Mean equivalent width",
        "Narrows",
        "Water level",
        "Banks",
    ),
    "landcover": ("All green", "Sealed", "Tree canopy", "Confidence"),
    "buildings": ("Buildings",),
    "roads": ("Street trees",),
    "street_shade": ("Street shade",),
    "biomass": ("Biomass above ground", "CO2 equivalent", "Trees"),
    "symptoms": (
        "Visible symptoms",
        "Checked by hand",
        "Dieback candidates",
        "Sun during the flight",
    ),
}
FILES: dict[str, tuple[str, ...]] = {
    "ground": ("canopy/chm.tif", "odm_dem/dtm.tif", "analysis/ground_sigma.tif"),
    "trees": ("canopy/crowns.geojson", "canopy/crowns.csv", "analysis/trees.csv"),
    "landcover": (
        "analysis/landcover.tif",
        "analysis/confidence.tif",
        "analysis/water.geojson",
        "analysis/bare_land.geojson",
        "analysis/roads.geojson",
    ),
    "fields": ("analysis/fields.csv", "analysis/fields.geojson", "analysis/weak_patches.geojson"),
    "water": (
        "analysis/water_bodies.csv",
        "analysis/water_bodies.geojson",
        "analysis/river_widths.geojson",
    ),
    "zones": (
        "analysis/zones.csv",
        "analysis/zones.geojson",
        "analysis/places_to_plant.csv",
        "analysis/places_to_plant.geojson",
    ),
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
                "Brightness rank",
                f"{heat.get('index_mean_not_green') or 0:.2f} / "
                f"{heat.get('index_mean_green') or 0:.2f}",
                "mean rank, not green / green surfaces (0 to 1, relative to this map; sun and "
                "darkness, not temperature)",
            )
        )
    every += farm_tiles((surface.get("fields") or {}).get("farm") or {})
    every += field_tiles(surface.get("fields") or {})
    if (surface.get("fields") or {}).get("farm"):
        every += floor_tile(surface["fields"].get("crop_height_from") or {})
    if key == "zones":  # its own All green and Sealed, for the whole map
        every = town_tiles(surface.get("zones") or {}, surface.get("planting") or {})
    if key == "water":
        every = water_tiles(surface.get("water_bodies") or {})
    metrics = surface.get("metrics") or {}
    if "canopy_30_rule_met" in metrics:
        near = metrics.get("buildings_near_green_space_pct")
        target = metrics.get("canopy_target_pct", 30)
        reach = metrics.get("green_space_reach_m", 300)
        smallest = metrics.get("green_space_min_m2", 5000) / 10_000
        every.append(
            Tile(
                "30% canopy (measured)",
                "met" if metrics["canopy_30_rule_met"] else "not met",
                f"tree canopy {metrics.get('tree_canopy_pct', 0):.0f}% of the area "
                f"(target {target:g}%)",
            )
        )
        every.append(
            Tile(
                "300 m to green space (estimated)",
                "-" if near is None else f"{near:.0f}%",
                f"of homes within {reach:g} m of {smallest:g} ha of green, in a straight line and "
                "only what the map shows; the 3 (trees seen from each home) is not measured",
            )
        )
    wanted = {
        **TILE_TITLES,
        "heat": ("Sun hours", "Brightness rank"),
        "rule_3_30_300": ("30% canopy (measured)", "300 m to green space (estimated)"),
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


def _checked(card: Card, folder: Path) -> None:
    """Mark as checked: the issues were looked at; the card no longer asks for a check."""
    results = folder / "results"
    done = card.analysis.key in edits.checked(results)
    if not card.issues and not done:
        return

    def toggle(value: bool) -> None:
        edits.mark_checked(results, card.analysis.key, value)
        ui.navigate.reload()

    ui.checkbox(
        "I checked this (the issues above were looked at)",
        value=done,
        on_change=lambda e: toggle(bool(e.value)),
    ).mark("mark-checked")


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

        async def apply() -> None:
            note = ui.notification("Applying the corrections...", spinner=True, timeout=None)
            outcome = await run_job(apply_edits, str(folder))
            note.dismiss()
            if not outcome.ok:
                ui.notify(outcome.error or "Not applied.", type="negative", multi_line=True)
                return
            ui.notify("The corrections are in the numbers now.", type="positive")
            ui.navigate.reload()

        card = next(c for c in found.cards if c.analysis.key == key)
        with ui.row().classes("items-center gap-3").mark("analysis-head"):
            ui.label(analysis.title).classes("text-xl").mark("analysis-title")
            state_chip(card.state)
        ui.label(analysis.what).classes("text-base av-muted")
        editing = card.state not in ("not made", "off")
        trees, ground = editing and key in TREE_PAGES, editing and key == "ground"
        cover = editing and key == "landcover"
        other = EDITORS.get(key) if editing else None
        with ui.element("div").classes("w-full av-hub"):
            with ui.column().classes("av-hub-map gap-2"):
                outlines = [v for v in analysis.vectors if v in VECTORS and not trees]
                outlines.append("checked")  # the blocks being checked in full, on every page
                rmap = ResultMap(
                    folder,
                    offer=analysis.layers or ("orthophoto",),
                    outlines=outlines,
                    draw=DRAW if ground or cover else (other[1] if other else None),
                )
            with ui.column().classes("av-hub-side gap-3"):
                waiting = card.state == "waiting"
                editor = TreeEditor(folder, rmap, apply, waiting) if trees else None
                if ground:
                    GroundEditor(folder, rmap, apply, waiting)
                if cover:
                    LandCoverEditor(folder, rmap, apply, waiting)
                if other is not None:
                    other[0](folder, rmap, apply, waiting)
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
                if key == "fields" and editing:
                    BareSoilCard(folder)
                _checked(card, folder)
                _switch(card)
                _files(key, folder)
        if editor is not None:
            editor.table()
        if key == "indices" and card.state not in ("not made", "off"):
            index_guide()
        RunAgain(lambda: str(folder), lambda: ui.navigate.reload(), opened=False)
