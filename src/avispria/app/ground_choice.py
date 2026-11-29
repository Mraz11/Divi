# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Choose the ground model for the canopy heights, best source first (core/ground_sources.py).

The candidates: an outside ground model given by the person (LiDAR, leaf-off flight, survey or
a global model), the engine's ground from this flight, and Dīvi's own ground. Where the engine's
ground lies on a closed canopy, Dīvi's own replaces it (core/forest_ground.py). The ground the
flight saw (open ground and gaps, found without any ground model, so a ground lying on the
canopy cannot pass for seen) decides how open the area is, and so whether a global model beats
this flight's own ground; an outside model is then moved up or down to meet the flight where the
ground was seen.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import Affine
from rasterio.warp import reproject

from avispria.core.forest_ground import OwnGround, merge_engine, own_ground
from avispria.core.ground_sources import KINDS, OUTSIDE_KINDS, GroundChoice, align, rank


def onto(
    path: Path,
    shape: tuple[int, int],
    transform: Affine,
    crs: object,
    band: int = 1,
    resampling: Resampling = Resampling.bilinear,
) -> np.ndarray:
    """One band of the raster at ``path`` resampled onto the given grid (NaN = no data)."""
    return onto_bands(path, shape, transform, crs, (band,), resampling)[..., 0]


def onto_bands(
    path: Path,
    shape: tuple[int, int],
    transform: Affine,
    crs: object,
    bands: tuple[int, ...],
    resampling: Resampling = Resampling.bilinear,
) -> np.ndarray:
    """Several bands of ``path`` on the given grid (rows x cols x bands; NaN = no data).

    A source much finer than the grid (a 2 cm orthophoto onto 50 cm cells) is first read at
    about the grid's cell size, averaging in GDAL as it reads, all bands in one pass: warping
    every source pixel took most of the analysis time.
    """
    cell = abs(transform.a)
    out = np.full((len(bands), *shape), np.nan)
    with rasterio.open(path) as src:
        factor = cell / abs(src.res[0]) if src.crs == crs else 1.0
        if factor >= 2:
            small = (max(1, round(src.height / factor * 2)), max(1, round(src.width / factor * 2)))
            data = src.read(list(bands), out_shape=(len(bands), *small), resampling=resampling)
            data = data.astype(np.float64)
            if src.nodata is not None:
                data[data == src.nodata] = np.nan
            src_transform = src.transform * Affine.scale(
                src.width / small[1], src.height / small[0]
            )
            reproject(
                source=data,
                destination=out,
                src_transform=src_transform,
                src_crs=src.crs,
                src_nodata=np.nan,
                dst_transform=transform,
                dst_crs=crs,
                dst_nodata=np.nan,
                resampling=resampling,
            )
        else:
            for i, b in enumerate(bands):
                reproject(
                    source=rasterio.band(src, b),
                    destination=out[i],
                    dst_transform=transform,
                    dst_crs=crs,
                    dst_nodata=np.nan,
                    resampling=resampling,
                )
    return np.moveaxis(out, 0, -1)


def choose_ground(
    results_dir: Path,
    dsm: np.ndarray,
    transform: Affine,
    crs: object,
    window_m: float,
    ground_file: Path | None = None,
    ground_kind: str = "lidar",
    water: np.ndarray | None = None,
) -> tuple[np.ndarray, GroundChoice, np.ndarray, np.ndarray]:
    """The ground to use, the choice made, where this flight saw its ground, and where the
    canopy is (from its texture). ``water``: cells of open water (never seen ground)."""
    cell = abs(transform.a)
    candidates: dict[str, np.ndarray] = {}
    if ground_file is not None:
        if ground_kind not in OUTSIDE_KINDS:
            raise ValueError(
                f"an outside ground model is one of: {', '.join(OUTSIDE_KINDS)} "
                f"(not {ground_kind!r})"
            )
        outside = onto(ground_file, dsm.shape, transform, crs)
        if not np.isfinite(outside).any():
            raise ValueError(f"{ground_file.name} does not cover the mapped area")
        candidates[ground_kind] = outside
    try:
        mine: OwnGround | None = own_ground(dsm, cell, window_m, water)
    except ValueError:
        if not candidates:
            raise
        mine = None
    own: np.ndarray | None = None
    spanned, on_canopy = np.zeros(dsm.shape, bool), 0.0
    engine = results_dir / "odm_dem" / "dtm.tif"
    if engine.is_file():
        from_engine = onto(engine, dsm.shape, transform, crs)
        if mine is not None:
            from_engine, spanned, on_canopy = merge_engine(
                from_engine, mine.ground, mine.canopy, dsm
            )
        candidates["engine"] = from_engine
        own = from_engine
    elif mine is not None:
        candidates["estimated"] = mine.ground
        own = mine.ground
        spanned = mine.canopy & ~mine.seen
    seen = mine.seen if mine is not None else np.zeros(dsm.shape, bool)
    canopy = mine.canopy if mine is not None else np.zeros(dsm.shape, bool)
    area = max(1, int(np.isfinite(dsm).sum()))
    seen_pct = float(seen.sum() / area * 100)
    ranking = rank(list(candidates), seen_pct)
    kind = ranking[0]
    ground, shift, cells = candidates[kind], 0.0, 0
    if kind in OUTSIDE_KINDS:
        ground, shift, cells = align(ground, dsm, seen)
        ground = np.where(np.isfinite(ground), ground, own if own is not None else np.nan)
    choice = GroundChoice(
        kind,
        KINDS.index(kind) + 1,
        tuple(ranking),
        round(shift, 3),
        cells,
        round(seen_pct, 1),
        "",
        spanned_pct=0.0 if kind in OUTSIDE_KINDS else round(float(spanned.sum()) / area * 100, 1),
        engine_on_canopy_pct=on_canopy,
        canopy_pct=round(float(canopy.sum()) / area * 100, 1),
    )
    return ground, choice, seen, canopy
