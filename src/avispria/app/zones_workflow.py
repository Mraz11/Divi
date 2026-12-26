# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A town read whole and zone by zone (core/zones.py on the analysis maps).

The zones are drawn by hand (wards, campus blocks, a neighbourhood's streets) on the map of the
Town and zones page, or added from a file; they are kept with the corrections
(``edits/zones.json``) and measured every time the analysis runs: ``analysis/zones.geojson``
and ``analysis/zones.csv``, one row a zone. With or without zones the whole map is read as one
(``town``)."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import rasterio

from avispria.adapters import safe_write
from avispria.adapters.area_file import AreaFileError
from avispria.app import drawn_areas as D
from avispria.app.planting_workflow import places_in
from avispria.core import zones as Z

ANALYSIS_DIR = "analysis"
ZONES = "zones"  # the edit file of the zones drawn by hand
GEOJSON, TABLE = "zones.geojson", "zones.csv"
COLUMNS = ("id", "area_m2", "canopy_pct", "green_pct", "sealed_pct", "buildings_pct",
           "water_pct", "bare_pct", "building_height_m", "tree_height_m", "meets_30",
           "places_to_plant")  # fmt: skip
NOT_YET = (
    "no zones drawn yet: draw them (wards, blocks, streets) on the map of the Town and zones "
    "page, or give a file of them there, then apply"
)


class ZonesError(ValueError):
    """The zones could not be measured; the message says why."""


def drawn(results: Path) -> D.Rings:
    return D.drawn(results, ZONES)


def keep_drawn(results: Path, source: Path, *, replace: bool = False) -> int:
    """Add the zones of ``source`` (or put them in place of those drawn); returns how many."""
    try:
        return D.keep_drawn(results, ZONES, source, replace=replace)
    except AreaFileError as exc:
        raise ZonesError(str(exc)) from exc


def forget_drawn(results: Path) -> None:
    D.forget_drawn(results, ZONES)


def run_zones(results: Path) -> dict[str, Any]:
    """The whole town, and what each zone drawn for ``results`` holds; returns the summary's
    ``zones`` part."""
    out = results / ANALYSIS_DIR
    maps = D.read_maps(results)
    if maps is None:
        raise ZonesError("zones need the land cover and the orthophoto: run the analyses first")
    cell = abs(maps.grid.a)
    whole = Z.whole_town(maps.classes, maps.height, cell)
    town = {} if whole is None else {k: v for k, v in asdict(whole).items() if k != "id"}
    rings = drawn(results)
    if not rings:
        for name in (GEOJSON, TABLE):
            (out / name).unlink(missing_ok=True)
        return {"zones": 0, "note": NOT_YET, "town": town}
    labels = D.labels_of(rings, maps.crs, maps.grid, maps.classes.shape)
    places = places_in(results, labels, maps.grid, maps.crs)
    zones = {
        z.id: {**asdict(z), "places_to_plant": places.get(z.id, 0)}
        for z in Z.zone_stats(labels, maps.classes, maps.height, cell)
    }
    features = [
        {"type": "Feature", "geometry": D.geometry(ring), "properties": zones[i]}
        for i, ring in enumerate(rings, start=1)
        if i in zones
    ]
    safe_write.write_text(
        out / GEOJSON, json.dumps({"type": "FeatureCollection", "features": features})
    )
    table = io.StringIO()
    writer = csv.writer(table, lineterminator="\n")
    writer.writerow(COLUMNS)
    for row in zones.values():
        writer.writerow(["" if row[c] is None else row[c] for c in COLUMNS])
    safe_write.write_text(out / TABLE, table.getvalue())
    return {
        "zones": len(zones),
        "zones_ha": round(sum(z["area_m2"] for z in zones.values()) / 10_000, 2),
        "meeting_30": sum(bool(z["meets_30"]) for z in zones.values()),
        "town": town,
        "method": "zones drawn by hand; shares from the land cover (core/zones.py)",
    }


def zones_or_why(results: Path) -> dict[str, Any]:
    """``run_zones``, or why it could not run (the rest of the analysis goes on)."""
    try:
        return run_zones(results)
    except (ZonesError, AreaFileError, OSError, rasterio.errors.RasterioError) as exc:
        return {"error": str(exc)}
