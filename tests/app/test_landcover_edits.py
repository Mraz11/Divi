# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Land cover corrections: steps, limits, the preview and the analysis using them."""

import json
from pathlib import Path

import pytest
import rasterio
from pyproj import Transformer

from avispria.app import landcover_edits as le
from avispria.app.analysis_status import overview
from avispria.app.edits import EditError, EditFile
from avispria.app.landcover_preview import PREVIEW, inputs, look
from avispria.app.surface_workflow import run_analysis
from avispria.core.landcover import TREE
from avispria.core.profiles import profile
from forestscene import CRS, scene


def test_steps_and_limits() -> None:
    step = le.paint_step(TREE, [(90.0, 23.0), (90.1, 23.0), (90.1, 23.1)])
    assert step["class"] == TREE and len(step["ring"]) == 3
    with pytest.raises(EditError, match="cannot be painted"):
        le.paint_step(0, [(0, 0), (1, 0), (1, 1)])
    with pytest.raises(EditError, match="three corners"):
        le.paint_step(TREE, [(0, 0), (1, 1)])
    assert le.thresholds_step({"raised_m": "3"})["values"] == {"raised_m": 3.0}
    for bad, why in (
        ({"raised_m": 9}, "between"),
        ({"raised_m": "tall"}, "not a number"),
        ({"height": 1}, "not a class limit"),
        ({"low_m": 1.5, "raised_m": 1.2}, "below"),
    ):
        with pytest.raises(EditError, match=why):
            le.thresholds_step(bad)
    steps = [le.thresholds_step({"raised_m": 3}), step, le.thresholds_step({"low_m": 0.4})]
    assert le.limits(steps) == {"low_m": 0.4}  # the last thresholds step counts
    forest = profile("forest")
    assert le.with_limits(forest, steps).low_m == 0.4
    assert le.with_limits(forest, []) is forest
    with pytest.raises(EditError, match="below"):
        le.with_limits(forest, [le.thresholds_step({"low_m": 2.0})])
    assert le.record([], [], 0.5) is None


def _corner_area(root: Path) -> list[tuple[float, float]]:
    with rasterio.open(root / "odm_dem" / "dsm.tif") as src:
        left, top = src.bounds.left + 2, src.bounds.top - 2
    to_ll = Transformer.from_crs(CRS, "EPSG:4326", always_xy=True)
    corners = [(left, top), (left + 10, top), (left + 10, top - 10), (left, top - 10)]
    return [to_ll.transform(x, y) for x, y in corners]


def test_preview_then_analysis_use_the_corrections(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    first = run_analysis(root, "forest")
    canopy_before = first.result.metrics["tree_canopy_pct"]
    plain = look(root, [])
    assert plain.shares == plain.before  # the preview makes what the analysis made
    assert inputs(root) is inputs(root)  # read once
    steps = [le.paint_step(TREE, _corner_area(root)), le.thresholds_step({"raised_m": 2.5})]
    trial = look(root, steps)
    assert (root / PREVIEW).is_file()
    assert trial.shares["tree canopy"] > plain.shares["tree canopy"]
    EditFile(root, le.LANDCOVER).change(steps)
    state = {c.analysis.key: c.state for c in overview(root.parent).cards}
    assert state["landcover"] == state["trees"] == "waiting" and state["ground"] != "waiting"
    second = run_analysis(root, "forest")
    assert second.result.metrics["tree_canopy_pct"] > canopy_before
    summary = json.loads(second.summary_path.read_text("utf-8"))
    assert summary["landcover_edits"]["painted_areas"] == 1
    assert summary["landcover_edits"]["limits"] == {"raised_m": 2.5}
    assert summary["limits"]["raised_m"] == 2.5
    state = {c.analysis.key: c.state for c in overview(root.parent).cards}
    assert state["landcover"] in ("edited", "check")
    with pytest.raises(ValueError, match="not made yet"):
        inputs(tmp_path / "nothing")
