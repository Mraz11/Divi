# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rivers, canals, ponds and lakes one by one (core/waterbodies.py on the analysis maps):
``analysis/water_bodies.geojson`` (each body's outline, chars and floating plants included)
and ``analysis/water_bodies.csv``, one row a body."""

from __future__ import annotations

import csv
import io
from dataclasses import asdict
from pathlib import Path
from typing import Any

import rasterio

from avispria.adapters import safe_write
from avispria.app import drawn_areas as D
from avispria.app.map_files import write_outlines
from avispria.core import waterbodies as W

ANALYSIS_DIR = "analysis"
GEOJSON, TABLE = "water_bodies.geojson", "water_bodies.csv"
COLUMNS = tuple(W.WaterBody.__dataclass_fields__)


class WaterError(ValueError):
    """The water bodies could not be measured; the message says why."""


def run_water(results: Path) -> dict[str, Any]:
    """Find and measure the water bodies; returns the summary's ``water_bodies`` part."""
    out = results / ANALYSIS_DIR
    maps = D.read_maps(results)
    if maps is None:
        raise WaterError("water needs the land cover and the orthophoto: run the analyses first")
    found = W.water_bodies(maps.classes, maps.height, abs(maps.grid.a))
    rows = {b.id: asdict(b) for b in found.bodies}
    write_outlines(found.labels, rows, maps.grid, maps.crs, out / GEOJSON)
    table = io.StringIO()
    writer = csv.writer(table, lineterminator="\n")
    writer.writerow(COLUMNS)
    for row in rows.values():
        writer.writerow(["" if row[c] is None else row[c] for c in COLUMNS])
    safe_write.write_text(out / TABLE, table.getvalue())
    water = sum(b.water_m2 for b in found.bodies)
    floating = sum(b.floating_m2 for b in found.bodies)
    rivers = [b for b in found.bodies if b.kind == "river or canal"]
    shore = sum(b.shoreline_m for b in found.bodies) or 1.0

    def along(name: str) -> float:  # weighted by the length of shore
        return round(sum(getattr(b, name) * b.shoreline_m for b in found.bodies) / shore, 1)

    return {
        "bodies": len(found.bodies),
        "rivers": len(rivers),
        "ponds": len(found.bodies) - len(rivers),
        "water_ha": round(water / 10_000, 2),
        "floating_pct": round(100 * floating / max(water + floating, 1.0), 1),
        "char_ha": round(sum(b.char_m2 for b in found.bodies) / 10_000, 2),
        "widest_river_m": max((b.width_m or 0 for b in rivers), default=0) or None,
        "shoreline_km": round(shore / 1000, 2) if found.bodies else 0,
        "trees_10_pct": along("trees_10_pct"),
        "green_30_pct": along("green_30_pct"),
        "built_30_pct": along("built_30_pct"),
        "method": "open water and what it holds, banks within 10 and 30 m (core/waterbodies.py); "
        "no depth, no water level",
    }


def water_or_why(results: Path) -> dict[str, Any]:
    """``run_water``, or why it could not run (the rest of the analysis goes on)."""
    try:
        return run_water(results)
    except (WaterError, OSError, rasterio.errors.RasterioError) as exc:
        return {"error": str(exc)}
