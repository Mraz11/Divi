# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The ground corrected by hand, before the canopy heights are measured from it.

Two marks, both placed on the map:

* **Ground here** (a point): the surface at this place is the ground (an open courtyard the
  estimate missed, a path under a gap). The ground is lifted or lowered to meet the surface
  there, and the change fades out over ``REACH_M`` around it, so nearby heights follow.
* **Not ground** (an area): what the ground model took for ground here is not (a flat roof, a
  hedge, a parked truck). The ground inside is made again from the ground around the area, as
  if the area had not been seen.

The ground is never put above the surface. Each place a mark changes is counted in the summary.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage as ndi

REACH_M = 25.0  # a "ground here" point's change fades to nothing at this distance
SMOOTH_M = 6.0  # the ground rebuilt under a "not ground" area is smoothed over this width


@dataclass(frozen=True)
class GroundMarks:
    points: int = 0
    areas: int = 0
    area_m2: float = 0.0
    largest_change_m: float = 0.0  # the most the ground moved anywhere

    def record(self) -> dict[str, float]:
        return {
            "ground_points": self.points,
            "not_ground_areas": self.areas,
            "not_ground_m2": round(self.area_m2, 1),
            "largest_change_m": round(self.largest_change_m, 2),
        }


def _rebuild(ground: NDArray[np.float64], hole: NDArray[np.bool_], cell_m: float) -> None:
    """Fill ``hole`` from the ground around it (nearest, then smoothed), in place."""
    valid = np.isfinite(ground) & ~hole
    if not valid.any():
        return
    _, (ri, ci) = ndi.distance_transform_edt(~valid, return_indices=True)
    filled = ground[ri, ci]
    size = max(3, round(SMOOTH_M / cell_m) | 1)
    smooth = ndi.uniform_filter(filled, size=size, mode="nearest")
    ground[hole] = smooth[hole]


def apply_marks(
    dsm: NDArray[np.float64],
    ground: NDArray[np.float64],
    seen: NDArray[np.bool_],
    cell_m: float,
    points: Sequence[tuple[int, int]],
    not_ground: NDArray[np.bool_] | None,
    areas: int = 0,
) -> tuple[NDArray[np.float64], NDArray[np.bool_], GroundMarks]:
    """The ground and the "ground seen" mask after the marks; the inputs are not changed."""
    before = ground.copy()
    out, seen_out = ground.copy(), seen.copy()
    inside = dsm.shape[0], dsm.shape[1]
    hole = np.zeros(dsm.shape, bool) if not_ground is None else not_ground & np.isfinite(dsm)
    if hole.any():
        _rebuild(out, hole, cell_m)
        seen_out &= ~hole
    kept = [(r, c) for r, c in points if 0 <= r < inside[0] and 0 <= c < inside[1]]
    kept = [(r, c) for r, c in kept if np.isfinite(dsm[r, c]) and np.isfinite(out[r, c])]
    if kept:
        k = round(REACH_M / cell_m)
        weight = np.zeros(dsm.shape)
        moved = np.zeros(dsm.shape)
        for r, c in kept:
            delta = float(dsm[r, c] - out[r, c])
            r0, r1, c0, c1 = (
                max(0, r - k),
                min(inside[0], r + k + 1),
                max(0, c - k),
                min(inside[1], c + k + 1),
            )
            rr, cc = np.mgrid[r0:r1, c0:c1]
            w = np.clip(1 - np.hypot(rr - r, cc - c) * cell_m / REACH_M, 0.0, 1.0)
            weight[r0:r1, c0:c1] += w
            moved[r0:r1, c0:c1] += w * delta
            seen_out[r, c] = True
        touched = weight > 0
        out[touched] += moved[touched] / weight[touched] * np.minimum(1.0, weight[touched])
    out = np.where(np.isfinite(dsm) & np.isfinite(out), np.minimum(out, dsm), out)
    change = np.abs(out - before)
    largest = float(np.nanmax(change)) if np.isfinite(change).any() else 0.0
    marks = GroundMarks(len(kept), areas, float(hole.sum()) * cell_m * cell_m, largest)
    return out, seen_out, marks
