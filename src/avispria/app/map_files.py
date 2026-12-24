# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Writing the analysis' maps: class rasters with their colours, and outlines as GeoJSON in
WGS84 (one feature per label, its pieces together)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
import shapely.geometry
from rasterio.features import shapes
from rasterio.transform import Affine
from rasterio.warp import transform_geom

from avispria.adapters import safe_write
from avispria.adapters.safe_write import saving
from avispria.core.landcover import CLASSES

RECTANGLE_FILL = 0.75  # a roof filling this much of its enclosing rectangle is drawn as it
SLIVER_M2 = 1.0  # a piece of a roof smaller than this, cut off from the rest, is left out


def write_raster(path: Path, values: np.ndarray, grid: Affine, crs: object, colours: bool) -> None:
    profile_ = {
        "driver": "GTiff",
        "height": values.shape[0],
        "width": values.shape[1],
        "count": 1,
        "dtype": "uint8",
        "crs": crs,
        "transform": grid,
        "nodata": 0,
        "compress": "deflate",
    }
    with saving(path) as part, rasterio.open(part, "w", **profile_) as dst:
        dst.write(values, 1)
        if colours:
            dst.write_colormap(1, {k: (*rgb, 255) for k, (_, rgb) in CLASSES.items()})


def squared(geometry: dict[str, Any], cell_m: float) -> dict[str, Any]:
    """A roof's outline as a roof is drawn: its smallest enclosing rectangle when the roof fills
    most of it, otherwise its outline with the cell steps smoothed away."""
    shape = shapely.geometry.shape(geometry)
    if shape.is_empty or shape.area <= 0:
        return geometry
    box = shape.minimum_rotated_rectangle
    if box.area > 0 and shape.area / box.area >= RECTANGLE_FILL:
        return dict(shapely.geometry.mapping(box))
    return dict(shapely.geometry.mapping(shape.simplify(cell_m, preserve_topology=True)))


def write_outlines(
    labels: np.ndarray,
    records: dict[int, dict[str, Any]],
    grid: Affine,
    crs: object,
    path: Path,
    roofs: bool = False,
) -> Path:
    """One feature per label of ``labels`` (records by label), its pieces together; ``roofs``:
    drawn as roofs are, without slivers of a cell or two cut off from the roof."""
    cell = abs(grid.a)
    parts: dict[int, list[shapely.Geometry]] = {}
    for geometry, value in shapes(labels.astype(np.int32), mask=labels > 0, transform=grid):
        if int(value) in records:
            parts.setdefault(int(value), []).append(shapely.geometry.shape(geometry))
    features = []
    for value, found in parts.items():
        if roofs:
            biggest = max(g.area for g in found)
            kept = [g for g in found if g.area >= min(biggest, SLIVER_M2)]
            found = [
                shapely.geometry.shape(squared(shapely.geometry.mapping(g), cell)) for g in kept
            ]
        else:  # the 0.5 m cell steps smoothed away
            found = [g.simplify(cell / 2) for g in found]
        found = [g for g in found if not g.is_empty]
        if not found:
            continue
        shape = found[0] if len(found) == 1 else shapely.MultiPolygon(found)
        outline = transform_geom(crs, "EPSG:4326", shapely.geometry.mapping(shape), precision=7)
        features.append({"type": "Feature", "geometry": outline, "properties": records[value]})
    safe_write.write_text(path, json.dumps({"type": "FeatureCollection", "features": features}))
    return path
