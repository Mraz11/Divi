# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A farm's fields, drawn by hand and given once: what each holds, every time it is analysed."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
from typer.testing import CliRunner

from avispria.app.cli import app
from avispria.app.edits import EditFile
from avispria.app.fields_workflow import FIELDS, drawn, keep_drawn
from avispria.app.surface_workflow import run_analysis
from avispria.app.ui.pages.analysis_section import field_tiles
from forestscene import area_file, scene

runner = CliRunner()


def summary_of(root: Path) -> dict:  # type: ignore[type-arg]
    return json.loads((root / "analysis" / "surface_summary.json").read_text("utf-8"))


def test_fields_drawn_by_hand_are_kept_and_described(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    run_analysis(root, "farm")
    assert "no fields drawn yet" in summary_of(root)["fields"]["note"]
    assert not (root / "analysis" / "fields.csv").exists()
    farm = summary_of(root)["fields"]["farm"]  # the whole farm, fields drawn or not
    assert farm["area_m2"] > 0 and {"green_pct", "bare_pct", "crop_top_m", "state"} <= set(farm)

    strip = area_file(tmp_path, (0, 60), (0, 200), "kml")  # a strip of 30 m x 100 m
    found = runner.invoke(app, ["fields", str(root), "--drawn", str(strip)])
    assert found.exit_code == 0, found.output
    assert "1 field drawn by hand kept" in found.output and "1 fields, 0.3 ha" in found.output
    assert len(drawn(root)) == 1  # kept as a correction: drawn on the map like one
    assert EditFile(root, FIELDS).steps[0]["kind"] == "draw"
    run_analysis(root, "farm")  # used every time from then on
    fields = summary_of(root)["fields"]
    assert fields["fields"] == 1 and fields["fields_ha"] == 0.3
    with (root / "analysis" / "fields.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 1 and float(rows[0]["area_m2"]) == 3000.0 and rows[0]["state"]
    assert "crop_top_m" in rows[0]
    (feature,) = json.loads((root / "analysis" / "fields.geojson").read_text("utf-8"))["features"]
    assert feature["properties"]["id"] == 1 and feature["geometry"]["type"] == "Polygon"

    found = runner.invoke(app, ["fields", str(root), "--forget"])
    assert found.exit_code == 0 and drawn(root) == []
    assert "no fields drawn yet" in found.output


def test_fields_drawn_on_the_map_and_one_removed(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    run_analysis(root, "farm")
    ring = [[90.0, 23.0], [90.0001, 23.0], [90.0001, 23.0001]]
    EditFile(root, FIELDS).change([{"kind": "draw", "ring": ring}])
    assert drawn(root) == [ring]


def test_other_profiles_have_no_fields(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    run_analysis(root, "forest")
    assert "fields" not in summary_of(root)


def test_the_fields_on_the_land_cover_page() -> None:
    assert field_tiles({}) == []
    assert (
        field_tiles({"fields": 0, "note": "no fields drawn yet"})[0].hint == "no fields drawn yet"
    )
    states = {"bare or ploughed": 40, "green crop": 31}
    found = field_tiles({"fields": 71, "fields_ha": 4.3, "states": states})
    assert found[0].value == "71" and "4.3 ha" in found[0].hint
    assert found[1].value == "bare or ploughed" and "green crop 31" in found[1].hint


def test_a_low_corner_of_a_crop_field_is_a_weak_patch(tmp_path: Path) -> None:
    import rasterio

    from avispria.app.fields_workflow import run_fields
    from avispria.core import landcover as lc

    root, _ = scene(tmp_path)
    run_analysis(root, "farm")
    cover = root / "analysis" / "landcover.tif"
    with rasterio.open(cover, "r+") as dst:  # a crop over the whole map
        dst.write(np.full((dst.height, dst.width), lc.SHRUB, np.uint8), 1)
    with rasterio.open(root / "canopy" / "chm.tif", "r+") as dst:
        crop = np.full((dst.height, dst.width), 1.2, np.float32)
        crop[: dst.height // 4, : dst.width // 4] = 0.3  # a low corner
        dst.write(crop, 1)
    keep_drawn(root, area_file(tmp_path, (0, 200), (0, 200), "kml"))
    found = run_fields(root)
    assert found["weak_patches"] >= 1 and found["weak_ha"] > 0
    patches = json.loads((root / "analysis" / "weak_patches.geojson").read_text("utf-8"))
    assert {f["properties"]["why"] for f in patches["features"]} == {"lower"}
    assert patches["features"][0]["properties"]["field"] == 1
    with (root / "analysis" / "fields.csv").open(newline="", encoding="utf-8") as f:
        (row,) = list(csv.DictReader(f))
    assert float(row["weak_pct"]) > 0


def test_the_fields_page_says_what_the_crop_was_measured_from() -> None:
    from avispria.app.ui.pages.analysis_section import farm_tiles, floor_tile

    assert floor_tile({})[0].value == "ground" and "too low" in floor_tile({})[0].hint
    used = {"fields": {"bare soil": 3}, "reference": {"note": "lined up on roads", "lod_m": 0.08}}
    (tile,) = floor_tile(used)
    assert tile.value == "bare soil" and "3 fields" in tile.hint and "0.08 m" in tile.hint
    crop = farm_tiles({"crop_height_m": 1.1, "height_from": "bare soil"})[-1]
    assert "above the bare soil" in crop.hint and "too low" not in crop.hint
