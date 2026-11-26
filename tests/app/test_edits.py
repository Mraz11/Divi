# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Hand corrections next to the maps: undo, redo, reset, field tables, and the analysis using
them."""

import csv
import json
from pathlib import Path

import pytest
import rasterio
from pyproj import Transformer

from avispria.app import edits
from avispria.app.analysis_status import overview
from avispria.app.edits import EditError, EditFile
from avispria.app.surface_workflow import run_analysis
from forestscene import CRS, scene


def test_undo_redo_and_reset_are_steps(tmp_path: Path) -> None:
    f = EditFile(tmp_path, edits.TREES)
    assert f.steps == [] and not f.can_undo and not f.undo() and not f.redo()
    f.add(edits.tree_step("remove", 90.0, 23.0))
    f.add(edits.tree_step("add", 90.1, 23.1, values={"species": "Neem", "bogus": 1}))
    assert EditFile(tmp_path, edits.TREES).steps[1]["values"] == {"species": "Neem"}
    f.reset()
    assert f.steps == [] and f.can_undo
    assert f.undo() and len(f.steps) == 2
    assert f.undo() and len(f.steps) == 1 and f.can_redo
    assert f.redo() and len(EditFile(tmp_path, edits.TREES).steps) == 2
    f.add(edits.tree_step("remove", 90.2, 23.2))
    assert not f.can_redo  # a new change clears what redo would bring back
    assert edits.mtime(tmp_path, edits.TREES) is not None
    (tmp_path / "edits" / "ground.json").write_text("{broken", encoding="utf-8")
    with pytest.raises(EditError, match="could not be read"):
        EditFile(tmp_path, edits.GROUND)


def test_checked_marks(tmp_path: Path) -> None:
    edits.mark_checked(tmp_path, "trees")
    assert "trees" in edits.checked(tmp_path)
    edits.mark_checked(tmp_path, "trees", done=False)
    assert edits.checked(tmp_path) == {}


def test_a_field_table_becomes_steps(tmp_path: Path) -> None:
    table = tmp_path / "field.csv"
    table.write_text(
        "Latitude,Longitude,DBH,Height,Species,Notes\n23.1,90.2,35,12.5,Neem,leaning\n"
        "23.2,90.3,,,,\n",
        encoding="utf-8",
    )
    steps = edits.read_field_table(table)
    assert steps[0]["kind"] == "field" and steps[0]["values"] == {
        "height_m": 12.5,
        "dbh_cm": 35.0,
        "species": "Neem",
        "notes": "leaning",
    }
    assert "values" not in steps[1]
    table.write_text("x,y,height\n1,2,3\n", encoding="utf-8")
    with pytest.raises(EditError, match="lat and lon"):
        edits.read_field_table(table)
    table.write_text("lat,lon,dbh\n23,90,thick\n", encoding="utf-8")
    with pytest.raises(EditError, match="line 2"):
        edits.read_field_table(table)
    table.write_text("lat,lon\n123,90\n", encoding="utf-8")
    with pytest.raises(EditError, match="not a place"):
        edits.read_field_table(table)
    table.write_text("", encoding="utf-8")
    with pytest.raises(EditError, match="no trees"):
        edits.read_field_table(table)
    with pytest.raises(EditError, match="three corners"):
        edits.not_ground([(0, 0), (1, 1)])


def test_the_analysis_applies_the_edits(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    first = run_analysis(root, "forest").inventory
    assert first is not None and first.biomass is not None
    layer = json.loads((root / "analysis" / "trees.geojson").read_text("utf-8"))["features"]
    assert len(layer) == 9 and {f["properties"]["source"] for f in layer} == {"auto"}
    one, two = (f["geometry"]["coordinates"] for f in layer[:2])
    f = EditFile(root, edits.TREES)
    f.add(edits.tree_step("remove", *one))
    f.add(edits.tree_step("set", *two, values={"height_m": 25.0, "dbh_cm": 55.0}))
    with rasterio.open(root / "odm_dem" / "dsm.tif") as src:
        left, top = src.bounds.left + 8, src.bounds.top - 8  # open ground in the corner
    to_ll = Transformer.from_crs(CRS, "EPSG:4326", always_xy=True)
    g = EditFile(root, edits.GROUND)
    g.add(edits.ground_point(*to_ll.transform(left, top)))
    corners = [(left, top - 2), (left + 4, top - 2), (left + 4, top - 6)]
    g.add(edits.not_ground([to_ll.transform(x, y) for x, y in corners]))
    state = {c.analysis.key: c.state for c in overview(root.parent).cards}
    assert state["trees"] == state["biomass"] == state["landcover"] == "waiting"
    assert state["indices"] != "waiting"
    second = run_analysis(root, "forest").inventory
    state = {c.analysis.key: c.state for c in overview(root.parent).cards}
    assert state["trees"] == "edited" and state["ground"] in ("edited", "check")
    assert second is not None and second.biomass is not None
    assert len(second.biomass.trees) == 8
    assert second.biomass.agb_kg.median != first.biomass.agb_kg.median
    summary = json.loads(second.summary_path.read_text("utf-8"))
    assert summary["trees"]["edits"] == {
        "added": 0,
        "removed": 1,
        "moved": 0,
        "changed": 1,
        "not_found": 0,
    }
    rows = list(csv.DictReader(second.trees_path.read_text("utf-8").splitlines()))
    edited = next(r for r in rows if r["source"] == "edited")
    assert edited["height_corrected_m"] == "25.0" and edited["agb_route"] == "chave-dbh"
    canopy = json.loads((root / "canopy" / "canopy_summary.json").read_text("utf-8"))
    assert canopy["ground_edits"]["ground_points"] == 1
    assert canopy["ground_edits"]["not_ground_areas"] == 1


def test_grid_marks_land_where_they_were_put() -> None:
    from rasterio.transform import from_origin

    grid = from_origin(500_000, 2_600_000, 0.5, 0.5)
    to_ll = Transformer.from_crs(CRS, "EPSG:4326", always_xy=True)
    a = to_ll.transform(500_005.25, 2_599_990.25)
    b = to_ll.transform(500_010, 2_599_990)
    c = to_ll.transform(500_010, 2_599_980)
    d = to_ll.transform(500_005, 2_599_980)
    raw = [edits.ground_point(*a), edits.not_ground([a, b, c, d])]
    points, mask, areas = edits.ground_marks(raw, grid, CRS, (100, 100))
    assert points == [(19, 10)] and areas == 1
    assert mask is not None and 150 < mask.sum() < 250  # 5 m x 10 m at 0.5 m cells = 200
