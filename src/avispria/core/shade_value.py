# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How much useful shade a new tree would give, planted at each place (pure logic; used by
core/planting.py through app/planting_workflow.py).

A tree's shade is worth most where it falls on a street or a wall that would otherwise be in
the sun in the hot hours. For each hot hour of the flight day: the street and wall cells in the
sun (``shade.shadow_mask`` on the surface model as it is: what buildings and trees already shade
counts for nothing), then the sunny target area under a crown of ``CROWN_R_M`` whose shadow
falls ``CROWN_MID_M / tan(sun elevation)`` away from the trunk, opposite the sun. Summed over
the hours, in square metre hours: a tree at a place with 60 shades 60 m2 of sunny street or
wall for an hour, or 20 m2 for three. A grown tree is assumed (crown 3 m in radius, centred 6 m
up); a young one shades less and nearer. Worked on a 1 m grid.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage as ndi

from avispria.core.heat import coarse, fine
from avispria.core.shade import shadow_mask

FloatArray = NDArray[np.float64]
CROWN_R_M = 3.0
CROWN_MID_M = 6.0
MIN_SUN_DEG = 10.0  # lower sun: shadows too long and faint to plan by
GRID_M = 1.0


def _moved(values: FloatArray, dy: int, dx: int) -> FloatArray:
    """out[r, c] = values[r + dy, c + dx]; 0 outside."""
    out = np.zeros(values.shape)
    rows, cols = values.shape
    r0, r1 = max(0, -dy), min(rows, rows - dy)
    c0, c1 = max(0, -dx), min(cols, cols - dx)
    if r0 < r1 and c0 < c1:
        out[r0:r1, c0:c1] = values[r0 + dy : r1 + dy, c0 + dx : c1 + dx]
    return out


def shade_value(
    surface: FloatArray,
    targets: NDArray[np.bool_],
    cell_m: float,
    suns: Sequence[tuple[float, float]],
) -> FloatArray:
    """Square metre hours of sunny street and wall a grown tree at each cell would shade, over
    the hours of ``suns`` ((elevation, azimuth) in degrees, one per hour)."""
    factor = max(1, round(GRID_M / cell_m))
    ground = coarse(np.asarray(surface, dtype=float), factor)
    want = np.nan_to_num(coarse(targets.astype(float), factor), nan=0.0)
    step = cell_m * factor
    r = max(1, round(CROWN_R_M / step))
    yy, xx = np.mgrid[-r : r + 1, -r : r + 1]
    crown = (yy * yy + xx * xx <= r * r).astype(float)
    total = np.zeros(ground.shape)
    for elevation, azimuth in suns:
        if elevation < MIN_SUN_DEG:
            continue
        sunny = want * ~shadow_mask(ground, step, elevation, azimuth)
        under = ndi.convolve(sunny, crown, mode="constant") * step * step
        reach = CROWN_MID_M / math.tan(math.radians(elevation))
        away = math.radians(azimuth + 180.0)  # a shadow points away from the sun
        dx = round(reach * math.sin(away) / step)
        dy = round(-reach * math.cos(away) / step)  # rows run south
        total += _moved(under, dy, dx)
    return fine(total, factor, surface.shape)
