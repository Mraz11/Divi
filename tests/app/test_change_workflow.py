# SPDX-FileCopyrightText: 2026 Divi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Two flights over the same place: lined up, compared, and what changed written down."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import rasterio
from typer.testing import CliRunner

from avispria.app.change_workflow import CHANGE_DIR, ChangeError, run_change, save_change
from avispria.app.cli import app
from avispria.core import landcover as lc
from changescene import two_flights

runner = CliRunner()


def test_two_flights_are_compared_beyond_the_noise(tmp_path: Path) -> None:
    root, earlier = two_flights(tmp_path)
    found = run_change(root, earlier)
    a = found["alignment"]
    assert a["ok"] and a["dz_m"] == pytest.approx(0.3, abs=0.05) and a["lod_m"] < 0.2
    assert found["raised_m2"] > 0 and found["raised_m3"] > 0
    assert set(found["transitions"]) >= {"water_to_land_m2", "trees_lost_m2"}
    colour = found["colour"]
    assert colour["match"]["ok"] and colour["match"]["gains"][1] == pytest.approx(1.25, abs=0.05)
    assert colour["lod_points"] is not None and colour["greener_m2"] >= 0
    assert (root / CHANGE_DIR / "greenness_change.tif").is_file()
    with rasterio.open(root / CHANGE_DIR / "height_change.tif") as src:
        dz = src.read(1)
    assert np.nanmax(dz) > 5.0 and np.isnan(dz).any()  # small differences are not change
    with rasterio.open(root / CHANGE_DIR / "lod.tif") as src:
        lod = src.read(1)
    assert np.nanmin(lod) > 0 and found["lod_p90_m"] >= found["lod_median_m"] > 0
    with rasterio.open(root / CHANGE_DIR / "change.tif") as src:
        assert set(np.unique(src.read(1))) <= {0, 1, 2}
    save_change(root, earlier)
    summary = json.loads((root / "analysis" / "surface_summary.json").read_text("utf-8"))
    assert summary["change"]["alignment"]["ok"]


def test_a_folder_without_maps_is_refused(tmp_path: Path) -> None:
    root, _ = two_flights(tmp_path)
    with pytest.raises(ChangeError, match="no surface model"):
        run_change(root, tmp_path / "nowhere")


def test_the_command_line_compares_two_flights(tmp_path: Path) -> None:
    root, earlier = two_flights(tmp_path)
    found = runner.invoke(app, ["change", str(root), str(earlier)])
    assert found.exit_code == 0, found.output
    assert "lined up on" in found.output and "Raised:" in found.output


def test_the_change_map_is_coloured_alike_up_and_down() -> None:
    from avispria.app.figure import LAYERS

    info = LAYERS["height_change"]
    assert info.limits(-0.5, 4.0) == (-4.0, 4.0) and info.unit == "m"
    assert LAYERS["chm"].limits(1.0, 20.0) == (1.0, 20.0)


def test_the_greenness_change_layer_says_it_is_not_a_diagnosis() -> None:
    from avispria.app.figure import LAYERS

    info = LAYERS["greenness_change"]
    assert info.centred and "alike" in info.low_text and "alike" in info.high_text


def test_a_pond_that_rose_since_the_earlier_flight_is_found(tmp_path: Path) -> None:
    root, earlier = two_flights(tmp_path)
    for results in (root, earlier / "results"):
        with rasterio.open(results / "analysis" / "landcover.tif", "r+") as dst:
            classes = dst.read(1)
            classes[150:190, 150:190] = lc.GRASS  # open banks
            classes[155:185, 155:185] = lc.WATER  # a pond
            dst.write(classes, 1)
    with rasterio.open(earlier / "results" / "odm_dem" / "dsm.tif", "r+") as dst:
        dsm = dst.read(1)
        dsm[150:190, 150:190] -= 0.8  # the water and its bank's foot lower then
        dst.write(dsm, 1)
    found = run_change(root, earlier)
    (pond,) = found["water_levels"]
    assert pond["change_m"] == pytest.approx(0.8, abs=0.15) and pond["beyond_noise"]
