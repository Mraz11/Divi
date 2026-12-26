# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A bare-soil surface for a farm (core/crop_height.py): the surface model of a flight before
planting or after harvest, the floor crop heights are measured from.

Given as a surface model (a GeoTIFF such as ``odm_dem/dsm.tif``) or as the maps folder of that
earlier flight. It is copied onto the analysis grid as ``reference/bare_soil.tif`` and kept with
the maps, so the project does not depend on where the earlier flight is stored."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling

from avispria.app.drawn_areas import read_layer
from avispria.app.labels_sources import results_of

BARE_SOIL = "reference/bare_soil.tif"
DSM = "odm_dem/dsm.tif"


class BareSoilError(ValueError):
    """The bare-soil surface could not be kept; the message says why."""


def reference_file(results: Path) -> Path | None:
    path = results / BARE_SOIL
    return path if path.is_file() else None


def forget_reference(results: Path) -> None:
    (results / BARE_SOIL).unlink(missing_ok=True)


def _surface(source: Path) -> Path:
    if source.is_file():
        return source
    inside = results_of(source) / DSM
    if inside.is_file():
        return inside
    raise BareSoilError(
        f"no surface model at {source}: give the dsm.tif of the earlier flight or its maps folder"
    )


def keep_reference(results: Path, source: Path) -> Path:
    """Copy the surface of ``source`` onto this flight's analysis grid; returns where it is."""
    cover = results / "analysis" / "landcover.tif"
    if not cover.is_file():
        raise BareSoilError("the bare-soil surface needs the land cover: run the analyses first")
    surface = _surface(source)
    with rasterio.open(cover) as src:
        grid, crs, shape, profile = src.transform, src.crs, src.shape, src.profile
    try:
        with rasterio.open(surface) as src:
            nodata = src.nodata
        values = read_layer(surface, crs, grid, shape, (1,), Resampling.bilinear)[0]
    except rasterio.errors.RasterioError as exc:
        raise BareSoilError(f"{surface} is not a surface model Dīvi can read: {exc}") from exc
    values = values.astype(np.float32)
    if nodata is not None:
        values[values == nodata] = np.nan
    values[values == 0] = np.nan  # outside the earlier map (the warper fills with 0)
    if not np.isfinite(values).any():
        raise BareSoilError(f"{surface} does not cover this flight's map")
    out = results / BARE_SOIL
    out.parent.mkdir(parents=True, exist_ok=True)
    profile.update(dtype="float32", count=1, nodata=np.nan, compress="deflate")
    with rasterio.open(out, "w", **profile) as dst:
        dst.write(values, 1)
    return out


def read_reference(results: Path, crs: object, grid: object, shape: tuple[int, int]) -> np.ndarray:
    """The kept bare-soil surface on the given grid, or raises FileNotFoundError."""
    path = reference_file(results)
    if path is None:
        raise FileNotFoundError(BARE_SOIL)
    with rasterio.open(path) as src:
        if src.shape == shape and src.transform == grid:  # kept on this grid
            return src.read(1).astype(float)
    return read_layer(path, crs, grid, shape, (1,), Resampling.bilinear)[0].astype(float)
