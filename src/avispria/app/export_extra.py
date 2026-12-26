# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The rest of the export to QGIS (app/export_workflow.py): the GeoJSON helpers, and the outputs
of the farm, town, water, change and accuracy analyses. Each goes only when it was made."""

from __future__ import annotations

import csv
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import shapely
from pyproj import CRS, Transformer

from avispria.adapters.gpkg import Layer
from avispria.app.export_rasters import BandSpec
from avispria.core.qml import vector

Move = Callable[[shapely.Geometry], shapely.Geometry]

AREAS = (  # file, layer, (fill, line, width), title
    ("analysis/fields.geojson", "fields", ("", "#c9a227", 0.6), "fields and their crops"),
    ("analysis/weak_patches.geojson", "weak_patches", ("#ff9800", "#b35900", 0.3),
     "weak patches in the fields"),
    ("analysis/zones.geojson", "zones", ("", "#6a3d9a", 0.6), "town zones and their numbers"),
    ("analysis/places_to_plant.geojson", "places_to_plant", ("#b2df8a", "#33a02c", 0.3),
     "places to plant a tree, best first"),
    ("analysis/water_bodies.geojson", "water_bodies", ("", "#1f78b4", 0.6),
     "rivers, canals and ponds with their banks and levels"),
    ("edits/checked_areas.geojson", "checked_areas", ("", "#ffffff", 0.5),
     "blocks checked in full (training data)"),
)  # fmt: skip
CLASS_RASTERS = (  # copied whole: their colours travel with the file
    ("analysis/height_trust.tif", "where heights can be trusted (1 ground seen within 10 m, "
     "2 within 50 m, 3 farther)"),
    ("analysis/change/change.tif", "change since the earlier flight (1 higher, 2 lower)"),
)  # fmt: skip
CHANGE_RASTERS = (  # file, title, unit
    ("analysis/change/height_change.tif", "height change since the earlier flight", "m"),
    ("analysis/change/greenness_change.tif", "greenness change of the plants", "points"),
    ("analysis/change/lod.tif", "smallest height change that counts, by place", "m"),
)


def to_map(crs: CRS) -> Move:
    move = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    return lambda g: shapely.transform(
        g, lambda xy: np.column_stack(move.transform(xy[:, 0], xy[:, 1]))
    )


def geojson_layer(path: Path, name: str, kind: str, move: Move, style: str,
                  description: str) -> Layer | None:  # fmt: skip
    if not path.is_file():
        return None
    found = json.loads(path.read_text(encoding="utf-8"))
    features = [f for f in found.get("features", []) if f.get("geometry")]
    geoms = [move(shapely.geometry.shape(f["geometry"])) for f in features]
    rows = [
        {k: v for k, v in (f.get("properties") or {}).items() if k.lower() not in {"fid", "geom"}}
        for f in features
    ]
    if kind == "POLYGON" and any(g.geom_type == "MultiPolygon" for g in geoms):
        kind = "MULTIPOLYGON"
        geoms = [shapely.multipolygons([g]) if g.geom_type == "Polygon" else g for g in geoms]
    return Layer(name, kind, geoms, rows, description, style)


def number(text: str) -> Any:
    if text in {"", "None"}:
        return None
    try:
        return int(text)
    except ValueError:
        try:
            return float(text)
        except ValueError:
            return text


def _checkpoints(path: Path, crs: CRS) -> Layer | None:
    if not path.is_file():
        return None
    with path.open(encoding="utf-8", newline="") as f:
        rows = [{k: number(v) for k, v in row.items()} for row in csv.DictReader(f)]
    move = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    points = [shapely.Point(*move.transform(r["lon"], r["lat"])) for r in rows]
    style = vector("point", "#e31a1c", "#ffffff", 2.0, "name")
    return Layer("checkpoints", "POINT", points, rows, "checkpoints and the maps' errors", style)


def extra_vectors(results: Path, crs: CRS) -> list[Layer | None]:
    move = to_map(crs)
    found: list[Layer | None] = [
        geojson_layer(results / rel, name, "POLYGON", move, vector("polygon", *look), title)
        for rel, name, look, title in AREAS
    ]
    found.append(geojson_layer(results / "analysis" / "river_widths.geojson", "river_widths",
                               "LINESTRING", move, vector("line", "#ffffff", "#000000", 0.4),
                               "river widths, bank to bank, every 20 m"))  # fmt: skip
    found.append(_checkpoints(results / "analysis" / "accuracy" / "checkpoints.csv", crs))
    return found


def extra_rasters(results: Path, folder: Path) -> list[tuple[str, Any]]:
    jobs: list[tuple[str, Any]] = []
    for rel, what in CLASS_RASTERS:
        if (results / rel).is_file():
            jobs.append((what, (results / rel, folder / rel)))
    for rel, what, unit in CHANGE_RASTERS:
        if (results / rel).is_file():
            jobs.append((what, BandSpec(results / rel, 1, folder / rel, what, unit=unit,
                                        ramp="diverging")))  # fmt: skip
    return jobs
