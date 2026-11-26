# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Buildings, roads, 3-30-300 and symptom checks: steps, the grid, and the analysis."""

import csv
import json
from pathlib import Path

import pytest
import rasterio
from pyproj import Transformer

from avispria.app import map_edits as me
from avispria.app.analysis_status import overview
from avispria.app.edits import EditError, EditFile
from avispria.app.surface_workflow import run_analysis
from forestscene import CRS, scene


def test_steps_are_checked() -> None:
    with pytest.raises(EditError, match="two points"):
        me.road([(90.0, 23.0)], 6)
    with pytest.raises(EditError, match="wide"):
        me.road([(90.0, 23.0), (90.1, 23.0)], 90)
    with pytest.raises(EditError, match="height"):
        me.height(90.0, 23.0, 0.2)
    with pytest.raises(EditError, match="verdict"):
        me.verdict(90.0, 23.0, "maybe")
    with pytest.raises(EditError, match="three corners"):
        me.area("green", [(0, 0), (1, 1)])
    for bad, why in (
        ({"reach_m": 5}, "between"),
        ({"x": 1}, "not a 3-30-300"),
        ({"reach_m": "far"}, "number"),
    ):
        with pytest.raises(EditError, match=why):
            me.settings_step(bad)
    steps = [me.settings_step({"reach_m": 200}), me.settings_step({"canopy_target_pct": 20})]
    assert me.settings(steps) == {"canopy_target_pct": 20.0}


def test_the_analysis_uses_them(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    run_analysis(root, "urban")
    before = json.loads((root / "analysis" / "surface_summary.json").read_text("utf-8"))
    with rasterio.open(root / "odm_dem" / "dsm.tif") as src:
        b = src.bounds
    ll = Transformer.from_crs(CRS, "EPSG:4326", always_xy=True).transform
    corner = [ll(b.left + 2, b.top - 2), ll(b.left + 8, b.top - 2), ll(b.left + 8, b.top - 8)]
    EditFile(root, me.BUILDINGS).change(
        [me.area("draw", corner), me.height(*ll(b.left + 6, b.top - 3), 9.0)]
    )
    line = [ll(b.left + 2, b.bottom + 5), ll(b.right - 2, b.bottom + 5)]
    EditFile(root, me.ROADS).change([me.road(line, 5.0)])
    EditFile(root, me.RULE).change(
        [me.settings_step({"canopy_target_pct": 5}), me.area("green", corner)]
    )
    trees = list(csv.DictReader((root / "analysis" / "trees.csv").read_text().splitlines()))
    first = trees[0]
    EditFile(root, me.SYMPTOMS).change(
        [me.verdict(float(first["lon"]), float(first["lat"]), "symptoms")]
    )
    state = {c.analysis.key: c.state for c in overview(root.parent).cards}
    assert state["buildings"] == state["roads"] == state["rule_3_30_300"] == "waiting"
    run_analysis(root, "urban")
    after = json.loads((root / "analysis" / "surface_summary.json").read_text("utf-8"))
    m = after["metrics"]
    assert m["buildings"] == before["metrics"]["buildings"] + 1
    assert m["building_edits"]["heights"] == 1
    assert m["roads"] == before["metrics"].get("roads", 0) + 1
    assert m["canopy_target_pct"] == 5.0 and m["canopy_30_rule_met"]
    assert m["buildings_near_green_space_pct"] is not None
    assert after["hand_edits"] == {"buildings": 2, "roads": 1, "rule": 2}
    inv = json.loads((root / "analysis" / "inventory_summary.json").read_text("utf-8"))
    assert inv["symptoms"]["checked_by_hand"]["checked"] == 1
    rows = list(csv.DictReader((root / "analysis" / "trees.csv").read_text().splitlines()))
    assert sum(r["symptom_check"] == "symptoms" for r in rows) == 1
    state = {c.analysis.key: c.state for c in overview(root.parent).cards}
    assert state["roads"] == "edited" and state["symptoms"] in ("edited", "check")


def test_broken_corrections_stop_the_analysis(tmp_path: Path) -> None:
    from avispria.app.canopy_workflow import CanopyError

    root, _ = scene(tmp_path)
    (root / "edits").mkdir()
    (root / "edits" / "roads.json").write_text(
        json.dumps({"steps": [{"kind": "draw", "line": [[0, 0], [1, 1]]}]}), encoding="utf-8"
    )
    with pytest.raises(CanopyError, match="could not be read"):
        run_analysis(root, "urban")
