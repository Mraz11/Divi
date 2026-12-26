# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The analysis part of the Make maps results: land cover and what it adds up to."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from nicegui import ui

from avispria.app.ui.views import Tile, explain_issues
from avispria.app.ui.widgets import issue_cards, tile_row
from avispria.core.landcover import CLASSES
from avispria.core.profiles import profile
from avispria.core.safety import Issue

TITLES = {
    "forest": "Your forest",
    "farm": "Your farm",
    "urban": "Your town",
    "water": "Your river or water body",
}


def read_summary(out_dir: Path) -> Mapping[str, Any]:
    path = out_dir / "results" / "analysis" / "surface_summary.json"
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, Mapping) else {}


def analysis_tiles(m: Mapping[str, Any]) -> list[Tile]:
    tiles = [Tile("Tree canopy", f"{m.get('tree_canopy_pct', 0):.0f}%", "of the area")]
    if "green_pct" in m:  # land cover on
        tiles.append(
            Tile(
                "All green",
                f"{m.get('green_pct', 0):.0f}%",
                "trees, shrubs, grass, crops and green roofs",
            )
        )
        tiles.append(
            Tile("Sealed", f"{m.get('impervious_pct', 0):.0f}%", "roofs, paving and vehicles")
        )
    if m.get("buildings"):
        tiles.append(
            Tile(
                "Buildings",
                f"{m['buildings']}",
                f"{m.get('built_area_m2', 0):.0f} m2 of roof; rooftop vegetation "
                f"{m.get('rooftop_green_m2', 0):.0f} m2",
            )
        )
    if m.get("roads"):
        tiles.append(
            Tile(
                "Street trees",
                f"{m.get('street_trees', 0)}",
                f"{m.get('street_trees_per_100m', 0):.1f} per 100 m of road; "
                f"{m.get('street_tree_gaps', 0)} planting gap(s)",
            )
        )
    if m.get("street_shade_pct") is not None:
        tiles.append(
            Tile(
                "Street shade", f"{m['street_shade_pct']:.0f}%", "of roads shaded by trees at 14:00"
            )
        )
    if "confidence_mean" in m:
        tiles.append(
            Tile(
                "Confidence",
                f"{m.get('confidence_mean', 0):.0f} / 100",
                "how sure the land cover is (confidence.tif shows where)",
            )
        )
    return tiles


def farm_tiles(farm: Mapping[str, Any]) -> list[Tile]:
    """The whole farm read as one field (app/fields_workflow.py), fields drawn or not."""
    if not farm:
        return []
    top = farm.get("crop_top_m")
    middle = farm.get("crop_height_m")
    floor = farm.get("height_from") or "ground"
    return [
        Tile("Green crop", f"{farm.get('green_pct', 0):.0f}%", "of the farm: green plants"),
        Tile("In flower", f"{farm.get('flowering_pct', 0):.0f}%", "yellow crop (e.g. mustard)"),
        Tile("Bare or ploughed", f"{farm.get('bare_pct', 0):.0f}%", "soil showing"),
        Tile("Water", f"{farm.get('water_pct', 0):.0f}%", "flooded fields, ponds, canals"),
        Tile("Trees in the fields", f"{farm.get('trees_pct', 0):.0f}%", "trees, sheds, tall"),
        Tile(
            "Crop height",
            "-" if middle is None else f"{middle:.1f} m",
            "median of the crop"
            + ("" if top is None else f"; its top {top:.1f} m")
            + f", above the {floor}"
            + (
                " (below 0.3 m: rough; under a closed crop too low: give a bare-soil surface)"
                if floor == "ground"
                else ""
            ),
        ),
    ]


FLOORS = {
    "bare soil": "a flight before planting or after harvest, lined up on roads and roofs",
    "water": "the water of a flooded paddy: heights above the water, not the mud",
    "ground": "the ground model: too low under a closed crop (no soil seen)",
}


def floor_tile(used: Mapping[str, Any]) -> list[Tile]:
    """What each field's crop height was measured from (core/crop_height.py)."""
    froms = sorted((used.get("fields") or {}).items(), key=lambda kv: -kv[1])
    reference = used.get("reference") or {}
    if not froms and not reference:
        return [Tile("Crop height from", "ground", FLOORS["ground"])]
    main = froms[0][0] if froms else "bare soil"
    hint = "; ".join(f"{name}: {n} field{'s' if n != 1 else ''}" for name, n in froms)
    if reference:
        lod = reference.get("lod_m")
        hint += f"{'; ' if hint else ''}bare soil {reference.get('note', '')}" + (
            "" if lod is None else f", heights under {lod:.2f} m within the noise"
        )
    return [Tile("Crop height from", main, hint or FLOORS[main])]


def field_tiles(fields: Mapping[str, Any]) -> list[Tile]:
    """A farm's fields drawn by hand (app/fields_workflow.py): how many, and their states."""
    if not fields:
        return []
    if fields.get("error") or fields.get("note"):
        return [Tile("Fields", "-", str(fields.get("error") or fields.get("note")))]
    states = sorted((fields.get("states") or {}).items(), key=lambda kv: -kv[1])
    return [
        Tile("Fields", f"{fields.get('fields', 0)}", f"{fields.get('fields_ha', 0):g} ha, drawn"),
        Tile(
            "Field states",
            states[0][0] if states else "-",
            "; ".join(f"{name} {n}" for name, n in states) + " (by colour; crops not told apart)",
        ),
        Tile(
            "Weak patches",
            f"{fields.get('weak_patches', 0)}",
            f"{fields.get('weak_ha', 0):g} ha thinner or lower than the rest of their field: "
            "places to walk to (a guide, not a diagnosis)",
        ),
    ]


def town_tiles(zones: Mapping[str, Any], planting: Mapping[str, Any]) -> list[Tile]:
    """The whole town read as one (app/zones_workflow.py), its places to plant
    (app/planting_workflow.py), and its zones once drawn."""
    town = zones.get("town") or {}
    if not town:
        return []
    height = town.get("building_height_m")
    tiles = [
        Tile("Tree canopy", f"{town.get('canopy_pct', 0):.0f}%",
             "of the map; 30% or more meets the 3-30-300 rule" if town.get("meets_30")
             else "of the map; under the 30% of the 3-30-300 rule"),
        Tile("All green", f"{town.get('green_pct', 0):.0f}%", "grass, shrubs, trees, green roofs"),
        Tile("Sealed", f"{town.get('sealed_pct', 0):.0f}%", "paving and roofs (water runs off)"),
        Tile("Buildings", f"{town.get('buildings_pct', 0):.0f}%",
             "of the map under roofs" + ("" if height is None else f"; median {height:.0f} m")),
    ]  # fmt: skip
    if planting:
        tiles.append(Tile(
            "Places to plant", f"{planting.get('places', 0)}",
            f"{planting.get('by_road', 0)} by roads, {planting.get('near_buildings', 0)} near "
            f"buildings, {planting.get('paved', 0)} on paving (a pit); "
            + ("those whose shade would fall on sunny streets and walls in the afternoon first"
               if planting.get("shade_used") else "hottest first")
            + ". Check for pipes, cables and ownership on the ground",
        ))  # fmt: skip
    if zones.get("error") or zones.get("note"):
        return [*tiles, Tile("Zones", "-", str(zones.get("error") or zones.get("note")))]
    return [
        *tiles,
        Tile("Zones", f"{zones.get('zones', 0)}", f"{zones.get('zones_ha', 0):g} ha, drawn"),
        Tile("Zones at 30% canopy", f"{zones.get('meeting_30', 0)}",
             "of the zones drawn; the rest fall short (zones.csv has each)"),
    ]  # fmt: skip


def water_tiles(waters: Mapping[str, Any]) -> list[Tile]:
    """Rivers and water bodies (app/water_workflow.py)."""
    if not waters:
        return []
    if waters.get("error"):
        return [Tile("Water bodies", "-", str(waters["error"]))]
    width = waters.get("widest_river_m")
    narrow = waters.get("narrowest_river_m")
    return [
        Tile("Water bodies", f"{waters.get('bodies', 0)}",
             f"{waters.get('rivers', 0)} rivers or canals, {waters.get('ponds', 0)} ponds or "
             "lakes"),
        Tile("Open water", f"{waters.get('water_ha', 0):g} ha",
             "no depth: photogrammetry does not see through water; grey water is found where "
             "the 3D model had nothing to match, glare can still be missed: paint it as water, "
             "then apply"),
        Tile("Floating plants", f"{waters.get('floating_pct', 0):.0f}%",
             "of the water surface: water hyacinth and the like (or grass on low chars)"),
        Tile("Chars", f"{waters.get('char_ha', 0):g} ha", "bare sand or silt inside the water"),
        Tile("Mean equivalent width", "-" if width is None else f"{width:.0f} m",
             "the widest river or canal: its area over half its shoreline; chars and side "
             "channels bias it"),
        Tile("Water level", f"{waters.get('levels', 0)}",
             "bodies with a level read off the foot of their open bank"
             + (f", flown {waters['levels_date']}" if waters.get("levels_date") else "")
             + "; the drone's height reference, metres off between flights: compare two "
             "flights with the Analyse tool, which lines them up first"),
        Tile("Narrows", "-" if narrow is None else f"{narrow:.0f} m",
             f"measured across, bank to bank, at {waters.get('stations', 0)} places every 20 m "
             "(dashed white lines); chars count as river; the narrowest tenth of the river is "
             "this wide or less"),
        Tile("Banks", f"{waters.get('trees_10_pct', 0):.0f}% trees",
             f"within 10 m of {waters.get('shoreline_km', 0):g} km of shore; green within 30 m "
             f"{waters.get('green_30_pct', 0):.0f}%, built {waters.get('built_30_pct', 0):.0f}%"),
    ]  # fmt: skip


def show_analysis(out_dir: Path) -> None:
    summary = read_summary(out_dir)
    metrics = summary.get("metrics")
    if not isinstance(metrics, Mapping):
        return
    title = TITLES.get(str(summary.get("profile")), "Your map")
    if "+" in str(summary.get("profile")):
        title = f"Your map: {profile(str(summary['profile'])).title.lower()}"
    ui.label(title).classes("text-lg font-bold").mark("analysis-title")
    tile_row(analysis_tiles(metrics))
    preview = out_dir / "results" / "analysis" / "landcover_preview.png"
    if preview.is_file():
        ui.image(preview).classes("w-full max-w-xl").props("fit=contain")
        present = metrics.get("cover_pct") or {}
        with ui.row().classes("gap-2 flex-wrap").mark("landcover-legend"):
            for name, colour in CLASSES.values():
                if name in present:
                    with ui.row().classes("items-center gap-1"):
                        r, g, b = colour
                        ui.element("div").style(
                            f"width:14px;height:14px;border-radius:3px;background:rgb({r},{g},{b})"
                        )
                        ui.label(f"{name} {present[name]:.0f}%").classes("text-sm")
    found = summary.get("issues") or []
    issues = [Issue("warning", str(i.get("code", "")), str(i.get("message", ""))) for i in found]
    if issues:
        issue_cards(explain_issues(issues))
    ui.label(
        "Land cover is worked out from height, roughness and colour, with shadows predicted from "
        "the 3D model and the sun. Check a sample of it against the orthophoto before using the "
        "numbers; the files in results/analysis open in QGIS."
    ).classes("text-sm av-muted")
