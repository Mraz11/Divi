# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Areas drawn by hand on the analysis maps: a farm's fields, a town's zones.

Each kind is an edit file of ``draw`` steps (a ring of [longitude, latitude] each), drawn on a
page's map like any correction or added from a file (KML, KMZ, GeoJSON, shapefile). This module
keeps them and reads the maps they are measured on; app/fields_workflow.py and
app/zones_workflow.py measure them."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.transform import Affine
from rasterio.vrt import WarpedVRT

from avispria.adapters import overviews
from avispria.adapters.area_file import read_area_file
from avispria.app.edits import EditFile
from avispria.app.labels_sources import to_map_shape
from avispria.app.map_edits import area

Rings = list[list[list[float]]]


def drawn(results: Path, name: str) -> Rings:
    """The areas of the edit file ``name``: one ring of [longitude, latitude] each."""
    return [st["ring"] for st in EditFile(results, name).steps if st.get("kind") == "draw"]


def keep_drawn(results: Path, name: str, source: Path, *, replace: bool = False) -> int:
    """Add the areas of ``source`` to those kept (or put them in their place); returns how many.
    A file that cannot be read raises ``AreaFileError``. Undo takes them back."""
    polygons = read_area_file(source).polygons
    file = EditFile(results, name)
    new = [area("draw", list(p.exterior.coords)[:-1]) for p in polygons]
    file.change(new if replace else [*file.steps, *new])
    return len(new)


def forget_drawn(results: Path, name: str) -> None:
    EditFile(results, name).reset()


def geometry(ring: list[list[float]]) -> dict[str, Any]:
    return {"type": "Polygon", "coordinates": [[*ring, ring[0]]]}


def labels_of(rings: Rings, crs: Any, grid: Affine, shape: tuple[int, int]) -> np.ndarray:
    """The areas burnt into the grid: 1..n in drawing order, 0 outside (a later one on top)."""
    to_map = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    shapes = [(to_map_shape(geometry(r), to_map), i) for i, r in enumerate(rings, start=1)]
    if not shapes:
        return np.zeros(shape, np.int32)
    return rasterize(shapes, out_shape=shape, transform=grid, dtype="int32")


def read_layer(path: Path, crs: Any, grid: Affine, shape: tuple[int, int],
               bands: tuple[int, ...], resampling: Resampling) -> np.ndarray:  # fmt: skip
    """``bands`` of ``path`` on the grid ``grid``/``shape``. Averaged by GDAL's warper: a
    boundless windowed read samples instead, and textures then drown thin lines."""
    overviews.forget(path)
    size = {"width": shape[1], "height": shape[0]}
    with (
        rasterio.open(path) as src,
        WarpedVRT(src, crs=crs, transform=grid, resampling=resampling, **size) as vrt,
    ):
        return np.asarray(vrt.read(bands))


@dataclass(frozen=True)
class Maps:
    """The maps drawn areas are measured on, on the land cover's grid."""

    classes: np.ndarray
    grid: Affine
    crs: Any
    rgb: np.ndarray  # rows, columns, 3 (float)
    height: np.ndarray  # height above ground; NaN without a canopy height model
    dsm: np.ndarray | None = None  # the surface model on the same grid (None without one)


def read_maps(results: Path) -> Maps | None:
    """The land cover, orthophoto and height above ground; None before the analysis ran."""
    cover = results / "analysis" / "landcover.tif"
    ortho = results / "odm_orthophoto" / "odm_orthophoto.tif"
    chm = results / "canopy" / "chm.tif"
    surface = results / "odm_dem" / "dsm.tif"
    if not cover.is_file() or not ortho.is_file():
        return None
    with rasterio.open(cover) as src:
        classes, grid, crs = src.read(1), src.transform, src.crs
    shape = classes.shape
    rgb = read_layer(ortho, crs, grid, shape, (1, 2, 3), Resampling.average).transpose(1, 2, 0)
    height = (read_layer(chm, crs, grid, shape, (1,), Resampling.bilinear)[0].astype(float)
              if chm.is_file() else np.full(shape, np.nan))  # fmt: skip
    dsm = None
    if surface.is_file():
        dsm = read_layer(surface, crs, grid, shape, (1,), Resampling.bilinear)[0].astype(float)
        with rasterio.open(surface) as src:
            nodata = src.nodata
        dsm[(dsm == 0) | ((dsm == nodata) if nodata is not None else False)] = np.nan
    return Maps(classes, grid, crs, rgb.astype(float), height, dsm)
