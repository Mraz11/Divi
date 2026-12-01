# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Correcting trees and ground on the map: clicks, drawn areas, undo, and Apply."""

import asyncio
import csv
import json
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import User

from avispria.app import edits
from avispria.app.edits import EditFile
from avispria.app.inventory_workflow import TreeInputs
from avispria.app.ui.after_job import run_measure
from avispria.app.ui.pages.ground_editor import layers, mark_at
from avispria.app.ui.pages.tree_editor import circle, crowns, nearest_tree
from avispria.app.ui.state import STATE
from forestscene import scene

pytestmark = [pytest.mark.anyio, pytest.mark.nicegui_main_file("tests/ui/ui_main.py")]
LONG = 100
APPLY = 3000  # retries (300 s): Apply runs every analysis again, slow on a busy laptop


@pytest.fixture
def maps(tmp_path: Path) -> Path:
    results, _ = scene(tmp_path)
    run_measure(str(results.parent), "forest", TreeInputs())
    STATE.maps_folder = str(results.parent)
    return results.parent


def _trees(maps: Path) -> list[dict]:
    layer = json.loads((maps / "results" / "analysis" / "trees.geojson").read_text("utf-8"))
    return [f["geometry"]["coordinates"] for f in layer["features"]]


def _click(user: User, lon: float, lat: float) -> None:
    user.find(kind=ui.leaflet).trigger("map-click", {"latlng": {"lat": lat, "lng": lon}})


async def test_trees_are_corrected_on_the_map_and_applied(user: User, maps: Path) -> None:
    (lon, lat), (lon2, lat2) = _trees(maps)[:2]
    await user.open("/analyse/trees")
    await user.should_see("Correct the trees", retries=LONG)
    await user.should_see("9 trees, as found", retries=LONG)
    _click(user, lon, lat)  # Select is the first tool
    await user.should_see("Tree 1", retries=LONG)
    user.find(marker="tree-mode-remove").click()
    _click(user, lon2, lat2)
    await user.should_see("corrections: 1 removed", retries=LONG)
    user.find(marker="tree-mode-add").click()
    _click(user, lon2 + 0.0003, lat2)
    await user.should_see("1 added", retries=LONG)
    user.find(marker="tree-undo").click()
    await user.should_see("8 trees; corrections: 1 removed", retries=LONG)
    user.find(marker="tree-redo").click()
    await user.should_see("1 added", retries=LONG)
    user.find(marker="tree-mode-move").click()
    _click(user, lon, lat)
    await user.should_see("now click where its top really is", retries=LONG)
    _click(user, lon + 0.000005, lat)
    await user.should_see("1 moved", retries=LONG)
    user.find(marker="tree-mode-select").click()
    _click(user, lon, lat)
    user.find(marker="tree-dbh").type("45")
    user.find(marker="tree-species").type("Neem")
    user.find(marker="tree-save").click()
    await user.should_see("1 changed", retries=LONG)
    user.find(marker="tree-apply").click()
    await user.should_see("The corrections are in the numbers now.", retries=APPLY)
    # the page opened again and built (it no longer waits): only then may the test end
    await user.should_see("include these", retries=LONG)
    rows = list(
        csv.DictReader((maps / "results" / "analysis" / "trees.csv").read_text().splitlines())
    )
    assert len(rows) == 9 and any(r["species"] == "Neem" for r in rows)
    assert {r["source"] for r in rows} == {"auto", "edited", "added"}


async def test_reset_and_a_field_table(user: User, maps: Path, tmp_path: Path) -> None:
    lon, lat = _trees(maps)[0]
    table = tmp_path / "field.csv"
    table.write_text(f"lat,lon,height_m,dbh_cm\n{lat},{lon},11.5,30\n", encoding="utf-8")
    await user.open("/analyse/trees")
    await user.should_see("Correct the trees", retries=LONG)
    user.find(marker="field-table-input").type(str(table))
    user.find(marker="field-import").click()
    await user.should_see("1 trees from field.csv imported", retries=LONG)
    await user.should_see("1 changed")
    user.find(marker="tree-reset").click()
    await user.should_see("9 trees, as found", retries=LONG)
    assert EditFile(maps / "results", edits.TREES).can_undo


async def test_ground_is_marked_drawn_and_removed(user: User, maps: Path) -> None:
    lon, lat = _trees(maps)[0]
    await user.open("/analyse/ground")
    await user.should_see("Correct the ground", retries=LONG)
    await user.should_see("No marks", retries=LONG)
    _click(user, lon, lat)
    await user.should_see("1 ground point(s), 0 not-ground area(s)", retries=LONG)
    corners = [
        {"lat": lat, "lng": lon},
        {"lat": lat + 1e-4, "lng": lon},
        {"lat": lat, "lng": lon + 1e-4},
    ]
    user.find(kind=ui.leaflet).trigger("draw:created", {"layer": {"_latlngs": [corners]}})
    await user.should_see("1 ground point(s), 1 not-ground area(s)", retries=LONG)
    user.find(kind=ui.leaflet).trigger("draw:created", {"layer": {"_latlngs": [corners[:2]]}})
    await user.should_see("could not be read", retries=LONG)
    user.find(marker="ground-mode-remove").click()
    _click(user, lon + 2e-5, lat + 5e-5)  # inside the area
    await user.should_see("1 ground point(s), 0 not-ground area(s)", retries=LONG)
    _click(user, lon + 0.01, lat)
    await user.should_see("No mark there", retries=LONG)
    user.find(marker="ground-apply").click()
    await user.should_see("The corrections are in the numbers now.", retries=APPLY)
    # the page opened again and built (it no longer waits): only then may the test end
    await user.should_see("include these", retries=LONG)
    summary = json.loads((maps / "results" / "canopy" / "canopy_summary.json").read_text("utf-8"))
    assert summary["ground_edits"]["ground_points"] == 1


async def test_mark_as_checked(user: User, maps: Path) -> None:
    edits.mark_checked(maps / "results", "landcover")
    await user.open("/analyse/landcover")
    await user.should_see("I checked this", retries=LONG)
    user.find(marker="mark-checked").click()
    assert "landcover" not in edits.checked(maps / "results")
    await asyncio.sleep(0.5)  # the page opens again
    await user.should_see("Land cover", retries=LONG)


def test_shapes_and_hits() -> None:
    ring = circle(90.0, 23.0, 5.0, sides=8)
    assert len(ring) == 9 and ring[0] == ring[-1]
    trees = [{"id": 1, "lon": 90.0, "lat": 23.0, "diameter_m": 6.0}]
    assert nearest_tree(trees, 90.00002, 23.0)["id"] == 1  # about 2 m east
    assert nearest_tree(trees, 90.001, 23.0) is None
    assert crowns(trees)["features"][0]["properties"] == {"id": 1}
    steps = [
        edits.ground_point(90.0, 23.0),
        edits.not_ground([(90.1, 23.1), (90.2, 23.1), (90.2, 23.2), (90.1, 23.2)]),
    ]
    assert mark_at(steps, 90.0, 23.00001) == 0
    assert mark_at(steps, 90.15, 23.15) == 1 and mark_at(steps, 90.5, 23.5) is None
    drawn = layers(steps)
    assert len(drawn["ground"]["features"]) == 1 and len(drawn["not"]["features"]) == 1


async def test_land_cover_is_painted_previewed_and_applied(user: User, maps: Path) -> None:
    from avispria.app.landcover_edits import LANDCOVER

    lon, lat = _trees(maps)[0]
    await user.open("/analyse/landcover")
    await user.should_see("Correct the land cover", retries=LONG)
    await user.should_see("No corrections", retries=LONG)
    corners = [
        {"lat": lat, "lng": lon},
        {"lat": lat + 1e-4, "lng": lon},
        {"lat": lat + 1e-4, "lng": lon + 1e-4},
    ]
    user.find(kind=ui.leaflet).trigger("draw:created", {"layer": {"_latlngs": [corners]}})
    await user.should_see("1 painted area(s)", retries=LONG)
    await user.should_see("Preview, share of the area", retries=LONG)
    assert (maps / "results" / "edits" / "landcover_preview.tif").is_file()
    user.find(kind=ui.leaflet).trigger("draw:created", {"layer": {"_latlngs": [corners[:2]]}})
    await user.should_see("could not be read", retries=LONG)
    user.find(marker="paint-remove").click()
    _click(user, lon + 0.01, lat)
    await user.should_see("No painted area there", retries=LONG)
    _click(user, lon + 2e-5, lat + 5e-5)
    await user.should_see("No corrections", retries=LONG)
    user.find(marker="cover-undo").click()
    await user.should_see("1 painted area(s)", retries=LONG)
    user.find(marker="limits-keep").click()  # nothing moved: no limit set
    await user.should_see("Limits kept", retries=LONG)
    steps = EditFile(maps / "results", LANDCOVER).steps
    assert steps[-1] == {"kind": "thresholds", "values": {}}
    user.find(marker="limit-raised_m").trigger("update:model-value", 3.0)
    await asyncio.sleep(0.6)  # the preview follows the slider after a short pause
    user.find(marker="limits-keep").click()
    await user.should_see("1 limit(s) set", retries=LONG)
    steps = EditFile(maps / "results", LANDCOVER).steps
    assert steps[-1] == {"kind": "thresholds", "values": {"raised_m": 3.0}}
    user.find(marker="limits-profile").click()
    user.find(marker="show-confidence").click()
    user.find(marker="cover-apply").click()
    await user.should_see("The corrections are in the numbers now.", retries=APPLY)
    # the page opened again and built (it no longer waits): only then may the test end
    await user.should_see("include these", retries=LONG)
    summary = json.loads(
        (maps / "results" / "analysis" / "surface_summary.json").read_text("utf-8")
    )
    assert summary["landcover_edits"]["painted_areas"] == 1


def test_land_cover_shapes_and_changes() -> None:
    from avispria.app.landcover_preview import Look
    from avispria.app.ui.pages.landcover_editor import areas_by_class, changes
    from avispria.core.landcover import GRASS, TREE

    ring = [[90.0, 23.0], [90.1, 23.0], [90.1, 23.1]]
    steps = [
        {"kind": "paint", "class": TREE, "ring": ring},
        {"kind": "paint", "class": GRASS, "ring": ring},
        {"kind": "thresholds", "values": {}},
    ]
    found = areas_by_class(steps)
    assert set(found) == {TREE, GRASS} and len(found[TREE]["features"]) == 1
    look = Look(
        {"tree canopy": 5.0, "grass": 90.0}, {"tree canopy": 3.0, "grass": 90.05}, 80, Path()
    )
    assert changes(look) == [("tree canopy", 3.0, 5.0)]
