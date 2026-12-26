# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A river or a pond: the water bodies one by one, written with the analysis."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import numpy as np
import rasterio

from avispria.app.analysis_status import overview
from avispria.app.surface_workflow import run_analysis
from avispria.app.water_workflow import run_water
from avispria.core import landcover as lc
from avispria.core.profiles import PROFILES
from forestscene import scene


def summary_of(root: Path) -> dict:
    return json.loads((root / "analysis" / "surface_summary.json").read_text("utf-8"))


def test_the_water_profile() -> None:
    water = PROFILES["water"]
    assert water.water and "street_shade" in water.not_here and water.title.startswith("River")


def test_a_river_is_found_and_measured(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    run_analysis(root, "water")
    assert "water_bodies" in summary_of(root)
    cover = root / "analysis" / "landcover.tif"
    with rasterio.open(cover, "r+") as dst:  # a river across the map
        classes = dst.read(1)
        classes[80:120, :] = lc.WATER
        dst.write(classes, 1)
    found = run_water(root)
    assert found["bodies"] == 1 and found["rivers"] == 1 and found["water_ha"] > 0
    with (root / "analysis" / "water_bodies.csv").open(newline="", encoding="utf-8") as f:
        (row,) = list(csv.DictReader(f))
    assert row["kind"] == "river or canal" and float(row["width_m"]) == 20.0
    assert abs(float(row["width_median_m"]) - 20.0) <= 1.5 and int(row["stations"]) >= 2
    lines = json.loads((root / "analysis" / "river_widths.geojson").read_text("utf-8"))
    first = lines["features"][0]
    assert first["geometry"]["type"] == "LineString" and first["properties"]["body"] == 1
    (lon0, lat0), (lon1, lat1) = first["geometry"]["coordinates"]
    assert abs(lon0) <= 180 and abs(lat1) <= 90 and (lon0, lat0) != (lon1, lat1)
    assert found["narrowest_river_m"] is not None and found["stations"] >= 2
    outlines = json.loads((root / "analysis" / "water_bodies.geojson").read_text("utf-8"))
    assert outlines["features"][0]["properties"]["kind"] == "river or canal"
    summary = summary_of(root)
    summary["water_bodies"] = found
    (root / "analysis" / "surface_summary.json").write_text(json.dumps(summary), "utf-8")
    card = {c.analysis.key: c for c in overview(root.parent).cards}["water"]
    assert card.analysis.group == "Water" and card.number == "1 water body"
    assert np.isfinite(found["floating_pct"])


def test_other_profiles_have_no_water_page(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    run_analysis(root, "forest")
    assert "water_bodies" not in summary_of(root)
    assert "water" not in {c.analysis.key for c in overview(root.parent).cards}


def test_each_body_of_water_gets_its_level_stamped_with_the_flight_day(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    run_analysis(root, "water")
    with rasterio.open(root / "analysis" / "landcover.tif", "r+") as dst:
        classes = dst.read(1)
        classes[76:124, :] = lc.GRASS  # open banks
        classes[80:120, :] = lc.WATER  # a river across the map
        dst.write(classes, 1)
    sun = {"elevation_deg": 40, "azimuth_deg": 160, "local_date": "2026-12-20", "utc_offset_h": 6}
    (root.parent / "divi_provenance.json").write_text(json.dumps({"sun": sun}), "utf-8")
    found = run_water(root)
    assert found["levels_date"] == "2026-12-20" and found["levels"] >= 1
    with (root / "analysis" / "water_bodies.csv").open(encoding="utf-8") as f:
        row = next(csv.DictReader(f))
    assert row["level_m"] != "" and float(row["level_spread_m"]) >= 0
