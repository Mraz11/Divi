# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Places to plant a tree in a town (core/planting.py on the analysis maps).

Reads the land cover, the road outlines and the heat rank (when made), and writes
``analysis/places_to_plant.csv`` (one row a place, best first: longitude, latitude, score and
why) and ``analysis/places_to_plant.geojson`` (each place as a crown of 4 m, for the map)."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.features import rasterize
from scipy import ndimage as ndi

from avispria.adapters import safe_write
from avispria.app import drawn_areas as D
from avispria.app.heat_workflow import HEAT_DIR, day_suns
from avispria.app.labels_sources import to_map_shape
from avispria.app.paths import provenance_file
from avispria.core import landcover as lc
from avispria.core import planting as P
from avispria.core.heat import HOURS
from avispria.core.shade_value import shade_value

ANALYSIS_DIR = "analysis"
TABLE, GEOJSON = "places_to_plant.csv", "places_to_plant.geojson"
COLUMNS = ("id", "lon", "lat", "score", "by_road", "near_building", "paved", "heat",
           "shade_m2h")  # fmt: skip
HOT_HOURS = (12, 13, 14, 15)  # the hottest part of the day, local time
WALL_M = 3.0  # ground this close to a building is a wall's foot: its shade cools the wall
CROWN_M = 2.0  # the radius each place is drawn with


def _roads(out: Path, crs: Any, grid: Any, shape: tuple[int, int]) -> np.ndarray:
    path = out / "roads.geojson"
    if not path.is_file():
        return np.zeros(shape, bool)
    to_map = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    features = json.loads(path.read_text("utf-8")).get("features", [])
    shapes = [(to_map_shape(f["geometry"], to_map), 1) for f in features if f.get("geometry")]
    if not shapes:
        return np.zeros(shape, bool)
    return rasterize(shapes, out_shape=shape, transform=grid, dtype="uint8").astype(bool)


def _shade(results: Path, classes: np.ndarray, roads: np.ndarray, grid: Any, crs: Any,
           record: dict[str, Any] | None) -> np.ndarray | None:  # fmt: skip
    """Afternoon shade a grown tree would give each place (None without the flight day)."""
    dsm = results / "odm_dem" / "dsm.tif"
    if record is None:
        try:
            record = json.loads(provenance_file(results.parent).read_text("utf-8"))
        except (OSError, ValueError):
            return None
    suns, _ = day_suns(record or {}, grid, crs, classes.shape)
    if not suns or not dsm.is_file():
        return None
    hot = [sun for hour, sun in zip(HOURS, suns, strict=True) if hour in HOT_HOURS]
    surface = D.read_layer(dsm, crs, grid, classes.shape, (1,), Resampling.bilinear)[0]
    surface = np.where(surface == 0, np.nan, surface.astype(float))
    buildings = classes == lc.BUILDING
    walls = np.zeros(classes.shape, bool)
    if buildings.any():
        near = ndi.distance_transform_edt(~buildings) * abs(grid.a) <= WALL_M
        walls = near & ~buildings
    return shade_value(surface, roads | walls, abs(grid.a), hot)


def run_planting(results: Path, record: dict[str, Any] | None = None) -> dict[str, Any]:
    """Choose and write the places; returns the summary's ``planting`` part."""
    out = results / ANALYSIS_DIR
    with rasterio.open(out / "landcover.tif") as src:
        classes, grid, crs = src.read(1), src.transform, src.crs
    heat = None
    heat_file = out / HEAT_DIR / "heat_index.tif"
    if heat_file.is_file():
        with rasterio.open(heat_file) as src:
            if src.shape == classes.shape:
                heat = src.read(1).astype(float)
    roads = _roads(out, crs, grid, classes.shape)
    shade = _shade(results, classes, roads, grid, crs, record)
    spots = P.places_to_plant(classes, roads, heat, abs(grid.a), shade=shade)
    to_ll = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    xs, ys = grid * (np.array([s.col + 0.5 for s in spots]), np.array([s.row + 0.5 for s in spots]))
    table = io.StringIO()
    writer = csv.writer(table, lineterminator="\n")
    writer.writerow(COLUMNS)
    features = []
    angles = np.linspace(0, 2 * np.pi, 9)
    for i, (s, x, y) in enumerate(zip(spots, np.atleast_1d(xs), np.atleast_1d(ys), strict=True), 1):
        lon, lat = to_ll.transform(x, y)
        writer.writerow([i, f"{lon:.7f}", f"{lat:.7f}", s.score, s.by_road, s.near_building,
                         s.paved, "" if s.heat is None else s.heat,
                         "" if s.shade_m2h is None else s.shade_m2h])  # fmt: skip
        ring = [to_ll.transform(x + CROWN_M * np.cos(a), y + CROWN_M * np.sin(a)) for a in angles]
        features.append({
            "type": "Feature",
            "geometry": {"type": "Polygon", "coordinates": [[list(p) for p in ring]]},
            "properties": {"id": i, "score": s.score, "by_road": s.by_road,
                           "near_building": s.near_building, "paved": s.paved},
        })  # fmt: skip
    safe_write.write_text(out / TABLE, table.getvalue())
    safe_write.write_text(
        out / GEOJSON, json.dumps({"type": "FeatureCollection", "features": features})
    )
    return {
        "places": len(spots),
        "by_road": sum(s.by_road for s in spots),
        "near_buildings": sum(s.near_building for s in spots),
        "paved": sum(s.paved for s in spots),
        "heat_used": heat is not None,
        "shade_used": shade is not None,
        "shade_hours": list(HOT_HOURS) if shade is not None else [],
        "method": "open ground with room for a crown, ranked by heat and by the sunny street "
        "and wall a grown tree would put in afternoon shade on the flight day (or, without "
        "it, by roads and buildings) (core/planting.py, core/shade_value.py); not checked for "
        "pipes, cables or ownership",
    }


def places_in(results: Path, labels: np.ndarray, grid: Any, crs: Any) -> dict[int, int]:
    """How many places to plant fall in each labelled zone."""
    path = results / ANALYSIS_DIR / TABLE
    if not path.is_file():
        return {}
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        return {}
    to_map = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    xs, ys = to_map.transform([float(r["lon"]) for r in rows], [float(r["lat"]) for r in rows])
    cols, rws = ~grid * (np.asarray(xs), np.asarray(ys))
    r, c = np.floor(rws).astype(int), np.floor(cols).astype(int)
    ok = (r >= 0) & (r < labels.shape[0]) & (c >= 0) & (c < labels.shape[1])
    counts = np.bincount(labels[r[ok], c[ok]], minlength=int(labels.max()) + 1)
    return {i: int(counts[i]) for i in range(1, len(counts))}
