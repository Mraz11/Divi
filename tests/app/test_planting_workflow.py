# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Places to plant in a town: written with the analysis, counted per zone."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from avispria.app.surface_workflow import run_analysis
from avispria.app.zones_workflow import keep_drawn
from forestscene import area_file, scene


def summary_of(root: Path) -> dict:
    return json.loads((root / "analysis" / "surface_summary.json").read_text("utf-8"))


def test_a_town_gets_places_to_plant_counted_in_each_zone(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    keep_drawn(root, area_file(tmp_path, (0, 200), (0, 200), "kml"))  # the whole map, a zone
    run_analysis(root, "urban")
    planting = summary_of(root)["planting"]
    assert planting["places"] > 0 and {"by_road", "near_buildings", "paved"} <= set(planting)
    with (root / "analysis" / "places_to_plant.csv").open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == planting["places"]
    assert {"lon", "lat", "score", "by_road", "near_building", "paved"} <= set(rows[0])
    assert float(rows[0]["score"]) >= float(rows[-1]["score"])  # best first
    outlines = json.loads((root / "analysis" / "places_to_plant.geojson").read_text("utf-8"))
    assert len(outlines["features"]) == planting["places"]
    assert outlines["features"][0]["geometry"]["type"] == "Polygon"  # a crown of 4 m, drawn
    zone = json.loads((root / "analysis" / "zones.geojson").read_text("utf-8"))["features"][0]
    assert zone["properties"]["places_to_plant"] == planting["places"]


def test_a_forest_or_farm_gets_no_places_to_plant(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    run_analysis(root, "forest")
    assert "planting" not in summary_of(root)
    assert not (root / "analysis" / "places_to_plant.csv").exists()


def test_with_the_flight_day_places_are_ranked_by_afternoon_shade(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    sun = {"elevation_deg": 50, "azimuth_deg": 160, "local_date": "2026-12-15", "utc_offset_h": 6}
    (root.parent / "divi_provenance.json").write_text(json.dumps({"sun": sun}), "utf-8")
    run_analysis(root, "urban")
    planting = summary_of(root)["planting"]
    assert planting["shade_used"] and planting["shade_hours"] == [12, 13, 14, 15]
    with (root / "analysis" / "places_to_plant.csv").open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert "shade_m2h" in rows[0] and rows[0]["shade_m2h"] != ""
    assert "afternoon shade" in planting["method"]


def test_the_tile_says_what_the_places_are_ranked_by() -> None:
    from avispria.app.ui.pages.analysis_section import town_tiles

    town = {"town": {"canopy_pct": 10.0}}
    shaded = town_tiles(town, {"places": 3, "shade_used": True})
    assert any("afternoon first" in t.hint for t in shaded)
    plain = town_tiles(town, {"places": 3})
    assert any("hottest first" in t.hint for t in plain)
