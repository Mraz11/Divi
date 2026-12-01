# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Correcting buildings, roads, 3-30-300 and checking symptom candidates on the map."""

import csv
import json
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import User

from avispria.app import map_edits as me
from avispria.app.edits import EditFile
from avispria.app.inventory_workflow import TreeInputs
from avispria.app.ui.after_job import run_measure
from avispria.app.ui.pages.rule_editors import _candidates
from avispria.app.ui.pages.surface_editors import _on_drawn_road
from avispria.app.ui.state import STATE
from forestscene import scene

pytestmark = [pytest.mark.anyio, pytest.mark.nicegui_main_file("tests/ui/ui_main.py")]
LONG = 100
APPLY = 3000  # retries (300 s): Apply runs every analysis again, slow on a busy laptop


@pytest.fixture
def maps(tmp_path: Path) -> Path:
    results, _ = scene(tmp_path)
    run_measure(str(results.parent), "urban", TreeInputs())
    STATE.maps_folder = str(results.parent)
    return results.parent


def _first_tree(maps: Path) -> tuple[float, float]:
    rows = list(
        csv.DictReader((maps / "results" / "analysis" / "trees.csv").read_text().splitlines())
    )
    return float(rows[0]["lon"]), float(rows[0]["lat"])


def _click(user: User, lon: float, lat: float) -> None:
    user.find(kind=ui.leaflet).trigger("map-click", {"latlng": {"lat": lat, "lng": lon}})


def _draw(user: User, points: list[tuple[float, float]], kind: str = "polygon") -> None:
    corners = [{"lat": la, "lng": lo} for lo, la in points]
    shape = [corners] if kind != "polyline" else corners
    user.find(kind=ui.leaflet).trigger(
        "draw:created", {"layerType": kind, "layer": {"_latlngs": shape}}
    )


async def test_buildings(user: User, maps: Path) -> None:
    lon, lat = _first_tree(maps)
    await user.open("/analyse/buildings")
    await user.should_see("Correct the buildings", retries=LONG)
    _draw(user, [(lon, lat), (lon + 1e-4, lat), (lon + 1e-4, lat + 1e-4)])
    await user.should_see("Buildings: 1 drawn.", retries=LONG)
    user.find(marker="buildings-mode-remove").click()
    _click(user, lon, lat)
    await user.should_see("1 removed", retries=LONG)
    user.find(marker="buildings-mode-green").click()
    _click(user, lon, lat)
    await user.should_see("1 green roof(s)", retries=LONG)
    user.find(marker="buildings-mode-height").click()
    _click(user, lon, lat)
    await user.should_see("Enter the measured height", retries=LONG)
    user.find(marker="building-height").type("0.1")
    user.find(marker="building-height-save").click()
    await user.should_see("1 to 400 m", retries=LONG)
    user.find(marker="building-height").clear().type("9")
    user.find(marker="building-height-save").click()
    await user.should_see("1 height(s) set", retries=LONG)
    _draw(user, [(lon, lat)])
    await user.should_see("could not be read", retries=LONG)
    user.find(marker="buildings-undo").click()
    user.find(marker="buildings-redo").click()
    user.find(marker="buildings-apply").click()
    await user.should_see("The corrections are in the numbers now.", retries=APPLY)
    # the page opened again and built (it no longer waits): only then may the test end
    await user.should_see("include these", retries=LONG)


async def test_roads(user: User, maps: Path) -> None:
    lon, lat = _first_tree(maps)
    await user.open("/analyse/roads")
    await user.should_see("Correct the roads", retries=LONG)
    _draw(user, [(lon, lat), (lon + 3e-4, lat)], "polyline")
    await user.should_see("Roads: 1 drawn, 0 removed.", retries=LONG)
    user.find(marker="roads-mode-remove").click()
    _click(user, lon + 1.5e-4, lat)  # on the drawn road: the drawing goes
    await user.should_see("No corrections", retries=LONG)
    _click(user, lon, lat + 5e-4)
    await user.should_see("Roads: 0 drawn, 1 removed.", retries=LONG)
    user.find(marker="roads-reset").click()
    await user.should_see("No corrections", retries=LONG)


async def test_rule(user: User, maps: Path) -> None:
    lon, lat = _first_tree(maps)
    await user.open("/analyse/rule_3_30_300")
    await user.should_see("Correct the 3-30-300 inputs", retries=LONG)
    _click(user, lon, lat)  # Not a home is the first tool
    await user.should_see("1 not a home", retries=LONG)
    user.find(marker="rule-mode-green").click()
    _draw(user, [(lon, lat), (lon + 1e-4, lat), (lon + 1e-4, lat + 1e-4)])
    await user.should_see("1 green space(s) drawn", retries=LONG)
    user.find(marker="rule-mode-remove").click()
    _click(user, lon + 7e-5, lat + 2e-5)  # inside the green space
    await user.should_see("0 green space(s) drawn", retries=LONG)
    _click(user, lon, lat)
    await user.should_see("No corrections", retries=LONG)
    _click(user, lon + 0.01, lat)
    await user.should_see("No mark there", retries=LONG)
    user.find(marker="rule-reach_m").clear().type("5")
    user.find(marker="rule-keep").click()
    await user.should_see("between", retries=LONG)
    user.find(marker="rule-reach_m").clear().type("200")
    user.find(marker="rule-keep").click()
    await user.should_see("1 setting(s) changed", retries=LONG)
    assert me.settings(EditFile(maps / "results", me.RULE).steps)["reach_m"] == 200


async def test_symptoms(user: User, maps: Path) -> None:
    lon, lat = _first_tree(maps)
    await user.open("/analyse/symptoms")
    await user.should_see("Check the candidates", retries=LONG)
    await user.should_see("candidates not checked yet", retries=LONG)
    user.find(marker="next-candidate").click()
    user.find(marker="symptoms-mode-healthy").click()
    _click(user, lon, lat)
    await user.should_see("1 healthy", retries=LONG)
    _click(user, lon + 0.01, lat)
    await user.should_see("No tree there", retries=LONG)
    user.find(marker="symptoms-apply").click()
    await user.should_see("The corrections are in the numbers now.", retries=APPLY)
    # the page opened again and built (it no longer waits): only then may the test end
    await user.should_see("include these", retries=LONG)
    inv = json.loads((maps / "results" / "analysis" / "inventory_summary.json").read_text("utf-8"))
    assert inv["symptoms"]["checked_by_hand"]["healthy"] == 1


def test_helpers(tmp_path: Path) -> None:
    steps = [{"kind": "draw", "line": [[90.0, 23.0], [90.001, 23.0]]}, {"kind": "remove"}]
    assert _on_drawn_road(steps, 90.0005, 23.00003) == 0
    assert _on_drawn_road(steps, 90.0005, 23.001) is None
    assert _candidates(tmp_path / "none.csv") == []
    table = tmp_path / "trees.csv"
    table.write_text("id,lon,lat,crown_diameter_m,symptom_candidate\n1,90,23,,True\nx,1,2,3,\n")
    assert _candidates(table) == [
        {"id": 1, "lon": 90.0, "lat": 23.0, "diameter_m": 4.0, "candidate": True}
    ]


async def test_corrections_from_an_earlier_flight(user: User, maps: Path, tmp_path: Path) -> None:
    earlier, _ = scene(tmp_path / "earlier")
    lon, lat = _first_tree(maps)
    EditFile(earlier, me.ROADS).change([me.road([(lon, lat), (lon + 3e-4, lat)], 5.0)])
    await user.open("/analyse")
    await user.should_see("Corrections from an earlier flight", retries=LONG)
    user.find(marker="carry-button").click()
    await user.should_see("choose the maps folder of the earlier flight", retries=LONG)
    user.find(marker="carry-from-input").type(str(earlier.parent))
    user.find(marker="carry-button").click()
    await user.should_see("Copied: 1 roads", retries=LONG)
    assert len(EditFile(maps / "results", me.ROADS).steps) == 1
