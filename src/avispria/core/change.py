# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What changed between two flights over the same place (pure logic; app/change_workflow.py
reads the maps).

Two surface models never line up exactly: each flight's position is off by a metre or more
(consumer GNSS) and its heights by as much. Subtracting them as they are shows the error, not the
change. So:

1. **Line them up** on what did not change (``stable_ground``: roads and roofs in both flights;
   low bare ground or grass where there are too few): the earlier surface is moved by whole
   cells, up to ``MAX_SHIFT_M`` each way, to where the difference on that ground is least spread,
   then by the median height difference there (``align``).
2. **Level of detection**: the spread left on that ground (NMAD, a robust standard deviation)
   times 1.96 is the smallest change that can be told from noise at 95 % (``lod_m``). Smaller
   differences are not changes (``height_change``: NaN and code 0).
3. **What turned into what** (``transitions``), from the two land covers: water that became land
   (a char, a bank built up, a pond filled), land that became water (a bank washed away,
   flooding), trees lost (and lower by more than the level of detection) and trees gained.

The level of detection is worked out for each cell (``local_lod``): the spread on unchanging
ground, widened by how rough each surface is there beyond the unchanging ground's own roughness
(the spread of heights about a plane fitted in 1.5 m: leaf and gap in a crown, the edge of a
steep bank), as M3C2 widens it by the local roughness of the point clouds. So a change on a bare
road counts sooner than the same change in a crown.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from avispria.core import landcover as lc
from avispria.core.cover_parts import plane_spread

STABLE = (lc.PAVED, lc.BUILDING)
LOW = (lc.SOIL, lc.GROUND, lc.GRASS)  # second best: changes little in height
MIN_STABLE = 500  # cells of unchanging ground to line two flights up on
MAX_SHIFT_M = 3.0  # each way: consumer GNSS
SAMPLE = 40_000  # cells used to try each shift
MAD_TO_SD, LOD_Z = 1.4826, 1.96
RAISED, LOWERED = 1, 2


@dataclass(frozen=True)
class Alignment:
    ok: bool
    shift_rows: int  # the earlier surface is read this many cells further down ...
    shift_cols: int  # ... and to the right
    dz_m: float  # then raised by this much
    nmad_m: float  # spread of the difference left on unchanging ground
    lod_m: float  # 95 % level of detection
    cells: int
    note: str
    cell_m: float = 1.0


@dataclass(frozen=True)
class Change:
    dz: NDArray[np.float64]  # now minus before (m); NaN where not above the level of detection
    code: NDArray[np.uint8]  # RAISED, LOWERED, 0
    raised_m2: float
    lowered_m2: float
    raised_m3: float
    lowered_m3: float
    lod: NDArray[np.float64] | None = None  # per-cell level of detection (m), when worked out


def stable_ground(before: NDArray[Any], now: NDArray[Any]) -> NDArray[np.bool_]:
    """Cells that are road or roof in both flights; low ground in both when those are few."""
    hard = np.isin(before, STABLE) & np.isin(now, STABLE)
    if int(hard.sum()) >= MIN_STABLE:
        return np.asarray(hard)
    return np.asarray(hard | (np.isin(before, LOW) & np.isin(now, LOW)))


def moved(surface: NDArray[Any], rows: int, cols: int) -> NDArray[np.float64]:
    """``out[r, c] = surface[r + rows, c + cols]`` (NaN where that falls off the map)."""
    out = np.full(surface.shape, np.nan)
    n, m = surface.shape
    r0, r1 = max(0, -rows), min(n, n - rows)
    c0, c1 = max(0, -cols), min(m, m - cols)
    if r1 > r0 and c1 > c0:
        out[r0:r1, c0:c1] = surface[r0 + rows : r1 + rows, c0 + cols : c1 + cols]
    return out


def _nmad(values: NDArray[Any]) -> float:
    return float(np.median(np.abs(values - np.median(values))) * MAD_TO_SD)


def align(
    now: NDArray[Any], before: NDArray[Any], stable: NDArray[Any], cell_m: float
) -> Alignment:
    """Line the earlier surface up with this one on ``stable`` ground."""
    usable = stable & np.isfinite(now) & np.isfinite(before)
    rows, cols = np.nonzero(usable)
    if rows.size < MIN_STABLE:
        return Alignment(False, 0, 0, 0.0, math.nan, math.nan, int(rows.size),
                         "too little unchanging ground (roads, roofs, bare ground in both "
                         "flights) to line the two flights up: not compared", cell_m)  # fmt: skip
    if rows.size > SAMPLE:
        pick = np.random.default_rng(0).choice(rows.size, SAMPLE, replace=False)
        rows, cols = rows[pick], cols[pick]
    reach = max(1, math.ceil(MAX_SHIFT_M / cell_m))
    n, m = now.shape
    best: tuple[float, int, int] | None = None
    for dr in range(-reach, reach + 1):
        for dc in range(-reach, reach + 1):
            r, c = rows + dr, cols + dc
            inside = (r >= 0) & (r < n) & (c >= 0) & (c < m)
            diff = now[rows[inside], cols[inside]] - before[r[inside], c[inside]]
            diff = diff[np.isfinite(diff)]
            if diff.size < MIN_STABLE:
                continue
            spread = _nmad(diff)
            if best is None or spread < best[0] - 1e-9:
                best = (spread, dr, dc)
    if best is None:
        return Alignment(False, 0, 0, 0.0, math.nan, math.nan, int(rows.size),
                         "the two flights hardly overlap: not compared", cell_m)  # fmt: skip
    _, dr, dc = best
    diff = (now - moved(before, dr, dc))[usable]
    diff = diff[np.isfinite(diff)]
    dz, spread = float(np.median(diff)), _nmad(diff)
    edge = " (at the edge of the search: check the result)" if reach in (abs(dr), abs(dc)) else ""
    return Alignment(
        True, dr, dc, round(dz, 3), round(spread, 3), round(LOD_Z * spread, 3), int(diff.size),
        f"lined up on {int(diff.size)} cells of unchanging ground: moved "
        f"{math.hypot(dr, dc) * cell_m:.1f} m and {dz:+.2f} m{edge}", cell_m,
    )  # fmt: skip


def local_lod(
    now: NDArray[Any], aligned: NDArray[Any], stable: NDArray[Any], a: Alignment
) -> NDArray[np.float64]:
    """The level of detection of each cell: the spread on unchanging ground, widened by how
    rough each surface is there beyond what unchanging ground is (a crown's leaf and gap, a
    steep bank's edge), as M3C2 widens it by the local roughness of the point clouds."""

    def rough(surface: NDArray[Any]) -> NDArray[np.float64]:
        filled = np.where(np.isfinite(surface), surface, np.nanmedian(surface))
        return np.asarray(plane_spread(filled, a.cell_m), dtype=np.float64)

    r_now, r_then = rough(now), rough(aligned)
    usable = stable & np.isfinite(now) & np.isfinite(aligned)
    base = float(np.median(r_now[usable] ** 2 + r_then[usable] ** 2)) if usable.any() else 0.0
    extra = np.clip(r_now**2 + r_then**2 - base, 0.0, None)
    return np.asarray(LOD_Z * np.sqrt(a.nmad_m**2 + extra), dtype=np.float64)


def height_change(
    now: NDArray[Any], before: NDArray[Any], a: Alignment, stable: NDArray[Any] | None = None
) -> Change:
    """The changes above the level of detection, and how much ground rose and fell. With
    ``stable`` the level of detection is worked out for each cell (``local_lod``); without, it
    is one number for the whole map."""
    cell = a.cell_m * a.cell_m
    aligned = moved(before, a.shift_rows, a.shift_cols) + a.dz_m
    lod = None if stable is None else local_lod(now, aligned, stable, a)
    with np.errstate(invalid="ignore"):
        dz = now - aligned
        real = np.isfinite(dz) & (np.abs(dz) > (a.lod_m if lod is None else lod))
    code = np.zeros(dz.shape, np.uint8)
    code[real & (dz > 0)] = RAISED
    code[real & (dz < 0)] = LOWERED
    kept = np.where(real, dz, np.nan)
    up, down = code == RAISED, code == LOWERED
    return Change(
        kept,
        code,
        float(up.sum()) * cell,
        float(down.sum()) * cell,
        float(np.nansum(kept[up])) * cell,
        float(-np.nansum(kept[down])) * cell,
        lod,
    )


def transitions(
    before: NDArray[Any], now: NDArray[Any], dz: NDArray[Any], cell_m: float
) -> dict[str, float]:
    """What turned into what between the two land covers (m2)."""
    area = cell_m * cell_m
    seen = (before != lc.NO_DATA) & (now != lc.NO_DATA)
    was_water, is_water = before == lc.WATER, now == lc.WATER
    was_tree, is_tree = before == lc.TREE, now == lc.TREE
    with np.errstate(invalid="ignore"):
        lower = np.nan_to_num(dz, nan=0.0) < 0
        higher = np.nan_to_num(dz, nan=0.0) > 0

    def m2(where: NDArray[Any]) -> float:
        return round(float((where & seen).sum()) * area, 1)

    return {
        "water_to_land_m2": m2(was_water & ~is_water),
        "land_to_water_m2": m2(~was_water & is_water),
        "trees_lost_m2": m2(was_tree & ~is_tree & lower),
        "trees_gained_m2": m2(~was_tree & is_tree & higher),
    }
