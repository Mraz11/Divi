# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rivers, canals, ponds and lakes one by one (core/waterbodies.py on the analysis maps):
``analysis/water_bodies.geojson`` (each body's outline, chars and floating plants included)
and ``analysis/water_bodies.csv``, one row a body; ``analysis/river_widths.geojson``, the lines
across each river where its width was measured (in longitude and latitude)."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import rasterio
from pyproj import Transformer

from avispria.adapters import safe_write
from avispria.app import drawn_areas as D
from avispria.app.map_files import write_outlines
from avispria.app.paths import provenance_file
from avispria.core import landcover as lc
from avispria.core import waterbodies as W
from avispria.core.water_level import water_level

ANALYSIS_DIR = "analysis"
GEOJSON, TABLE, WIDTHS = "water_bodies.geojson", "water_bodies.csv", "river_widths.geojson"
COLUMNS = (*W.WaterBody.__dataclass_fields__, "level_m", "level_spread_m")


class WaterError(ValueError):
    """The water bodies could not be measured; the message says why."""


def run_water(results: Path) -> dict[str, Any]:
    """Find and measure the water bodies; returns the summary's ``water_bodies`` part."""
    out = results / ANALYSIS_DIR
    maps = D.read_maps(results)
    if maps is None:
        raise WaterError("water needs the land cover and the orthophoto: run the analyses first")
    found = W.water_bodies(maps.classes, maps.height, abs(maps.grid.a))
    rows = {b.id: asdict(b) | _level(maps, found.labels == b.id) for b in found.bodies}
    write_outlines(found.labels, rows, maps.grid, maps.crs, out / GEOJSON)
    table = io.StringIO()
    writer = csv.writer(table, lineterminator="\n")
    writer.writerow(COLUMNS)
    for row in rows.values():
        writer.writerow(["" if row[c] is None else row[c] for c in COLUMNS])
    safe_write.write_text(out / TABLE, table.getvalue())
    _write_widths(found.transects, maps.grid, maps.crs, out / WIDTHS)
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
        "narrowest_river_m": min(
            (b.width_p10_m for b in rivers if b.width_p10_m is not None), default=None
        ),
        "stations": len(found.transects),
        "levels": sum(1 for r in rows.values() if r["level_m"] is not None),
        "levels_date": _flight_day(results),
        "shoreline_km": round(shore / 1000, 2) if found.bodies else 0,
        "trees_10_pct": along("trees_10_pct"),
        "green_30_pct": along("green_30_pct"),
        "built_30_pct": along("built_30_pct"),
        "method": "open water and what it holds, banks within 10 and 30 m, rivers measured "
        f"across every {W.STATION_M:.0f} m (core/waterbodies.py); the level read off the foot "
        "of the bank, in the drone's height reference (core/water_level.py); no depth",
    }


def _level(maps: D.Maps, body: Any) -> dict[str, Any]:
    """The body's level off its bank (none without a surface model or open bank)."""
    found = None
    if maps.dsm is not None:
        open_water = body & (maps.classes == lc.WATER)
        found = water_level(maps.dsm, open_water, maps.classes, abs(maps.grid.a))
    if found is None:
        return {"level_m": None, "level_spread_m": None}
    return {"level_m": found.level_m, "level_spread_m": found.spread_m}


def _flight_day(results: Path) -> str | None:
    try:
        record = json.loads(provenance_file(results.parent).read_text("utf-8"))
    except (OSError, ValueError):
        return None
    day = (record.get("sun") or {}).get("local_date") if isinstance(record, dict) else None
    return str(day) if day else None


def _write_widths(transects: list[W.Transect], grid: Any, crs: Any, path: Path) -> None:
    to_ll = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)

    def lonlat(cell: tuple[float, float]) -> list[float]:
        x, y = grid * (cell[1] + 0.5, cell[0] + 0.5)  # column, row: the cell's centre
        lon, lat = to_ll.transform(x, y)
        return [round(lon, 7), round(lat, 7)]

    features = [
        {
            "type": "Feature",
            "geometry": {"type": "LineString", "coordinates": [lonlat(t.start), lonlat(t.end)]},
            "properties": {"body": t.body, "width_m": t.width_m},
        }
        for t in transects
    ]
    safe_write.write_text(path, json.dumps({"type": "FeatureCollection", "features": features}))


def water_or_why(results: Path) -> dict[str, Any]:
    """``run_water``, or why it could not run (the rest of the analysis goes on)."""
    try:
        return run_water(results)
    except (WaterError, OSError, rasterio.errors.RasterioError) as exc:
        return {"error": str(exc)}
