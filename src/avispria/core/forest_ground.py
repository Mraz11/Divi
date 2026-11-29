# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The ground under a closed canopy, from the places where this flight saw the ground.

A photogrammetric ground model (the engine's SMRF classification, or any filter that only looks
at the surface) cannot tell a wide, closed forest from a hill: inside a stand of trees a few
hundred metres across, with no gap, it puts the ground on the canopy. Canopy heights there come
out near 0 m, the forest is mapped as grass and no tree is found. This module finds the ground
without being fooled that way:

1. **The canopy, from its texture.** Leaves make a rough surface: the height varies by
   decimetres within a couple of metres. Grass, roads, soil, water and roofs are smooth. Where
   most of a 5 m window is rough, there is canopy (small smooth openings inside it included).
   This needs no ground at all, so it cannot follow the canopy.
2. **Where the ground was seen.** On a coarser grid (2 m or more), the lowest surface in each
   cell; the cells that are smooth, outside the canopy and not standing above their
   surroundings (a progressive morphological filter, Zhang et al. 2003, as wide as the largest
   building) are open ground. Water is left out: the surface over it is guesswork.
3. **Spanned under the canopy.** The ground under the canopy is the smoothest surface that meets
   the open ground all round it (a membrane: Laplace's equation, solved on the coarse grid). On
   flat or gently sloping land, as under most plantations and lowland forests, this is close.
   Under a forested hill it cuts under the hill: a ground model from outside (LiDAR, a survey,
   a global bare-earth model) is then needed.
4. **Gaps.** Low places inside the canopy that lie close to the spanned ground are gaps where the
   ground was seen; they are added and the ground spanned again.

``merge_engine`` keeps the engine's ground wherever it is good (it follows small ditches and
kerbs better), and takes this ground where the engine's lies more than about a metre above it:
there it was on the canopy.

The thresholds are stated assumptions, not measurements; each is next to its constant.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage as ndi
from scipy import sparse
from scipy.sparse.linalg import spsolve

from avispria.core.canopy import ground_cells

FloatArray = NDArray[np.float64]
BoolArray = NDArray[np.bool_]

ROUGH_WINDOW_M = 2.5
ROUGH_M = 0.25  # height spread (1 sd) within 2.5 m above this: leaves, not ground or a roof
CANOPY_WINDOW_M = 5.0
CANOPY_SHARE = 0.4  # this share of a 5 m window rough: canopy
CANOPY_HOLE_M2 = 100.0  # smaller smooth openings inside the canopy belong to it
COARSE_M = 2.0  # the ground is found and spanned on a grid at least this coarse
MAX_SPAN_CELLS = 250_000  # the coarse grid grows for big maps, so spanning stays quick
GAP_ABOVE_M = 1.0  # a low place in the canopy this close above the spanned ground is a gap
GAP_BELOW_M = 2.0  # ... or this far below it
GAP_DEPTH_M = 3.0  # ... and a hole: this much below the canopy within 10 m around it
GAP_AROUND_M = 10.0
CLEARING_M2 = 2500.0  # an opening enclosed by canopy smaller than this is checked like a gap
SEEN_TOLERANCE_M = 0.5  # the surface this close to the ground: the ground was seen there
ON_CANOPY_M = 1.0  # an engine ground this much above the spanned ground lies on the canopy


@dataclass(frozen=True)
class OwnGround:
    ground: FloatArray  # on the fine grid; NaN where the surface is NaN
    seen: BoolArray  # cells where the ground was seen (open ground and gaps)
    canopy: BoolArray  # cells under a canopy (from texture alone)
    gaps_pct: float  # share of the canopy where the ground was seen through a gap
    coarse_m: float


def roughness(dsm: FloatArray, cell_m: float, window_m: float = ROUGH_WINDOW_M) -> FloatArray:
    """Standard deviation of the surface within ``window_m`` (NaN cells left out)."""
    size = max(3, round(window_m / cell_m) | 1)
    valid = np.isfinite(dsm)
    z = np.where(valid, dsm, 0.0)
    w = ndi.uniform_filter(valid.astype(float), size, mode="constant")
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = ndi.uniform_filter(z, size, mode="constant") / w
        square = ndi.uniform_filter(z * z, size, mode="constant") / w
        spread = np.sqrt(np.clip(square - mean * mean, 0.0, None))
    return np.where(valid, spread, np.nan)


def closed_canopy(dsm: FloatArray, cell_m: float) -> BoolArray:
    """Cells under a canopy: most of the 5 m around them is rough (leaves)."""
    valid = np.isfinite(dsm)
    rough = np.nan_to_num(roughness(dsm, cell_m)) > ROUGH_M
    size = max(3, round(CANOPY_WINDOW_M / cell_m) | 1)
    share = ndi.uniform_filter(rough.astype(float), size, mode="constant")
    canopy = share > CANOPY_SHARE
    holes = ndi.binary_fill_holes(canopy) & ~canopy
    labels, n = ndi.label(holes)
    if n:
        sizes = ndi.sum(holes, labels, np.arange(1, n + 1)) * cell_m * cell_m
        canopy |= np.isin(labels, np.flatnonzero(sizes < CANOPY_HOLE_M2) + 1)
    return np.asarray(canopy & valid)


def _blocks(values: FloatArray, factor: int) -> FloatArray:
    """``values`` cut into ``factor`` x ``factor`` blocks (rows, cols, factor * factor)."""
    rows, cols = -(-values.shape[0] // factor), -(-values.shape[1] // factor)
    padded = np.full((rows * factor, cols * factor), np.nan)
    padded[: values.shape[0], : values.shape[1]] = values
    blocks = padded.reshape(rows, factor, cols, factor).swapaxes(1, 2)
    return blocks.reshape(rows, cols, factor * factor)


def block_min(values: FloatArray, factor: int) -> FloatArray:
    """The lowest finite value in each block (NaN where a block has none)."""
    blocks = _blocks(values, factor)
    with np.errstate(invalid="ignore"):
        low = np.min(np.where(np.isnan(blocks), np.inf, blocks), axis=-1)
    return np.where(np.isinf(low), np.nan, low)


def block_share(mask: BoolArray, factor: int) -> FloatArray:
    """The share of each block that is set (cells outside the grid count as not set)."""
    blocks = _blocks(mask.astype(float), factor)
    return np.asarray(np.nansum(blocks, axis=-1) / (factor * factor))


def span(values: FloatArray, known: BoolArray) -> FloatArray:
    """``values`` where ``known``; elsewhere (where ``values`` is finite) the smoothest surface
    that meets them (Laplace's equation, 4 neighbours). A piece with no known cell around it
    gets the median of the known values."""
    valid = np.isfinite(values)
    known = known & valid
    out = np.where(known, values, np.nan)
    unknown = valid & ~known
    if not unknown.any():
        return out
    if not known.any():
        return np.where(valid, np.nanmedian(values), np.nan)
    pieces, _ = ndi.label(unknown)
    touching = ndi.binary_dilation(known) & unknown
    reached = np.unique(pieces[touching])
    lonely = unknown & ~np.isin(pieces, reached[reached > 0])
    out[lonely] = float(np.median(values[known]))
    solve = unknown & ~lonely
    index = np.full(values.shape, -1, dtype=np.int64)
    index[solve] = np.arange(int(solve.sum()))
    rows_i, cols_i = np.nonzero(solve)
    count = np.zeros(rows_i.size)
    rhs = np.zeros(rows_i.size)
    a_rows: list[NDArray[np.int64]] = []
    a_cols: list[NDArray[np.int64]] = []
    filled = np.where(known, values, 0.0)
    for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        r, c = rows_i + dr, cols_i + dc
        inside = (r >= 0) & (r < values.shape[0]) & (c >= 0) & (c < values.shape[1])
        r, c = np.where(inside, r, 0), np.where(inside, c, 0)
        neighbour = inside & valid[r, c]
        count += neighbour
        is_known = neighbour & known[r, c]
        rhs += np.where(is_known, filled[r, c], 0.0)
        is_free = neighbour & solve[r, c]
        a_rows.append(index[rows_i[is_free], cols_i[is_free]])
        a_cols.append(index[r[is_free], c[is_free]])
    n_free = rows_i.size
    off_r, off_c = np.concatenate(a_rows), np.concatenate(a_cols)
    matrix = sparse.csr_matrix(
        (
            np.concatenate([count, -np.ones(off_r.size)]),
            (
                np.concatenate([np.arange(n_free), off_r]),
                np.concatenate([np.arange(n_free), off_c]),
            ),
        ),
        shape=(n_free, n_free),
    )
    out[solve] = spsolve(matrix.tocsc(), rhs)
    return out


def upsample(coarse: FloatArray, factor: int, shape: tuple[int, int]) -> FloatArray:
    """Bilinear from coarse cell centres to the fine grid (``factor`` fine cells per coarse)."""
    if factor == 1:
        return coarse[: shape[0], : shape[1]].copy()
    holes = np.isnan(coarse)
    if holes.all():
        return np.full(shape, np.nan)
    if holes.any():  # outside the data: the nearest value, only so the edges blend
        nearest = ndi.distance_transform_edt(holes, return_distances=False, return_indices=True)
        coarse = coarse[tuple(nearest)]
    rows = (np.arange(shape[0]) + 0.5) / factor - 0.5
    cols = (np.arange(shape[1]) + 0.5) / factor - 0.5
    rr, cc = np.meshgrid(rows, cols, indexing="ij")
    return np.asarray(ndi.map_coordinates(coarse, [rr, cc], order=1, mode="nearest"))


def _small_openings(covered: BoolArray, coarse_m: float) -> BoolArray:
    """Openings enclosed by canopy smaller than CLEARING_M2: a patch of low shrubs inside a
    forest looks like open ground to a filter, so these are only taken where they are gaps."""
    openings = ndi.binary_fill_holes(covered) & ~covered
    labels, n = ndi.label(openings)
    if not n:
        return np.zeros(covered.shape, bool)
    sizes = ndi.sum(openings, labels, np.arange(1, n + 1)) * coarse_m * coarse_m
    return np.asarray(np.isin(labels, np.flatnonzero(sizes < CLEARING_M2) + 1))


def _gaps(
    dsm: FloatArray,
    low: FloatArray,
    spanned: FloatArray,
    covered: BoolArray,
    openings: BoolArray,
    factor: int,
    coarse_m: float,
) -> BoolArray:
    """Coarse cells where the ground was seen through the canopy: close to the ground spanned
    from the open ground and, under the canopy, a hole well below the canopy around it."""
    with np.errstate(invalid="ignore"):
        near = (low - spanned <= GAP_ABOVE_M) & (low - spanned >= -GAP_BELOW_M)
    blocks = _blocks(dsm, factor)
    with np.errstate(invalid="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # blocks with no data
        top = np.nanmedian(blocks, axis=-1)
    has = np.isfinite(top)
    size = max(3, round(GAP_AROUND_M / coarse_m) | 1)
    weight = ndi.uniform_filter(has.astype(float), size, mode="constant")
    with np.errstate(invalid="ignore", divide="ignore"):
        around = ndi.uniform_filter(np.where(has, top, 0.0), size, mode="constant") / weight
        deep = around - low >= GAP_DEPTH_M
    return np.asarray(near & ((covered & deep) | openings))


def coarse_factor(dsm: FloatArray, cell_m: float) -> int:
    """Fine cells per coarse cell: at least COARSE_M, more for big maps."""
    cells = max(1, int(np.isfinite(dsm).sum()))
    size_m = max(COARSE_M, cell_m * float(np.sqrt(cells / MAX_SPAN_CELLS)))
    return max(1, round(size_m / cell_m))


def own_ground(
    dsm: FloatArray,
    cell_m: float,
    max_window_m: float = 80.0,
    water: BoolArray | None = None,
) -> OwnGround:
    """The ground from this flight's surface alone, spanned under the canopy (see the module
    text). ``max_window_m``: wider than the largest building; ``water``: cells of open water."""
    if cell_m <= 0:
        raise ValueError("cell_m must be positive")
    valid = np.isfinite(dsm)
    if not valid.any():
        raise ValueError("the surface model is empty")
    canopy = closed_canopy(dsm, cell_m)
    factor = coarse_factor(dsm, cell_m)
    coarse_m = factor * cell_m
    low = block_min(dsm, factor)
    covered = block_share(canopy, factor) > 0.5
    wet = np.zeros(low.shape, bool) if water is None else block_share(water & valid, factor) > 0.25
    flat = ground_cells(low, coarse_m, max(max_window_m, 3 * coarse_m))
    small = _small_openings(covered, coarse_m)
    seen = flat & ~covered & ~small & ~wet & np.isfinite(low)
    if not seen.any():
        seen = flat & ~wet & np.isfinite(low)  # all canopy: the filter alone, as before
    if not seen.any():
        raise ValueError("no cell looks like bare ground: the ground cannot be estimated")
    spanned = span(low, seen)  # water is not seen ground: the ground is spanned over it too
    gap = _gaps(dsm, low, spanned, covered, small & flat, factor, coarse_m) & ~wet
    if gap.any():
        seen = seen | gap
        spanned = span(low, seen)
    ground = upsample(spanned, factor, dsm.shape)
    ground = np.where(valid, np.minimum(ground, dsm), np.nan)
    fine_seen = upsample(seen.astype(float), factor, dsm.shape) > 0.5
    with np.errstate(invalid="ignore"):
        fine_seen &= valid & (dsm - ground <= SEEN_TOLERANCE_M)
    if water is not None:
        fine_seen &= ~water
    under = max(1, int(covered.sum()))
    return OwnGround(
        ground,
        np.asarray(fine_seen),
        canopy,
        round(float(gap.sum()) / under * 100, 1),
        coarse_m,
    )


def merge_engine(
    engine: FloatArray, own: FloatArray, canopy: BoolArray, dsm: FloatArray
) -> tuple[FloatArray, BoolArray, float]:
    """The engine's ground where it is good, the spanned ground where the engine's lies on the
    canopy (more than ``ON_CANOPY_M`` above it), blended over half a metre so no step appears.
    Returns the ground, the cells taken from the spanned ground, and the share of the canopy
    where the engine's ground was within ``ON_CANOPY_M`` of the surface (on the canopy)."""
    with np.errstate(invalid="ignore"):
        lift = engine - own
        weight = np.clip((lift - ON_CANOPY_M / 2) / ON_CANOPY_M, 0.0, 1.0)
        weight = np.where(np.isfinite(engine), weight, 1.0)
        ground = np.where(np.isfinite(engine), engine, own) + weight * (
            own - np.where(np.isfinite(engine), engine, own)
        )
        on_top = canopy & (dsm - engine <= ON_CANOPY_M)
    replaced = np.asarray(weight > 0.5) & np.isfinite(own)
    on_canopy = float(on_top.sum()) / max(1, int(canopy.sum())) * 100
    return ground, replaced, round(on_canopy, 1)
