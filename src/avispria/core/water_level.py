# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The water's level, read off the foot of its bank (pure logic; used by app/water_workflow.py
and app/change_workflow.py).

Photogrammetry cannot measure the water itself: the moving, mirror-like surface gives the
matching nothing to hold, and the engine stretches a sheet across from the banks. The open bank
just beside the water can be measured, and where it meets the water it is at the water's level.
So the level is the median height of the open ground (bare soil, grass, paving) within
``BANK_M`` of the water; trees, buildings and reeds overhanging the edge are left out. On steep
banks it reads a little high (the ring climbs the bank).

The surface model's heights come from the drone's GNSS, off by a metre or more from flight to
flight, so a level is a stamp for this flight, not a gauge reading. Two flights' levels compare
once they are lined up on unchanging ground (``level_change``, after core/change.py's alignment),
and a change counts only beyond the level of detection; with ground control points the level is
in their height reference too.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage as ndi

from avispria.core import landcover as lc

OPEN_BANK = (lc.SOIL, lc.GROUND, lc.GRASS, lc.PAVED)
BANK_M = 0.6  # narrow: a wider ring climbs the bank
MIN_BANK = 20  # cells of open bank needed for a level
SAME_BODY_M = 30.0  # the earlier flight's water this close to a body is the same body
MAD_TO_SD = 1.4826


@dataclass(frozen=True)
class Level:
    level_m: float  # height of the bank's foot (the surface model's reference)
    spread_m: float  # robust sd of the bank heights used
    cells: int


@dataclass(frozen=True)
class LevelChange:
    now_m: float
    then_m: float
    change_m: float  # now minus then (the earlier surface lined up on this flight's)
    beyond_noise: bool  # larger than the level of detection


def water_level(
    surface: NDArray[Any], water: NDArray[Any], classes: NDArray[Any], cell_m: float
) -> Level | None:
    """The level of ``water`` from the open ground at its edge, or None (too little of it)."""
    away = np.asarray(ndi.distance_transform_edt(~water)) * cell_m
    bank = (away > 0) & (away <= BANK_M) & np.isin(classes, OPEN_BANK) & np.isfinite(surface)
    heights = surface[bank]
    if heights.size < MIN_BANK:
        return None
    middle = float(np.median(heights))
    spread = float(np.median(np.abs(heights - middle)) * MAD_TO_SD)
    return Level(round(middle, 3), round(spread, 3), int(heights.size))


def level_change(
    now: NDArray[Any],
    then_aligned: NDArray[Any],
    water_now: NDArray[Any],
    classes_now: NDArray[Any],
    classes_then: NDArray[Any],
    cell_m: float,
    lod_m: float,
) -> LevelChange | None:
    """How a body of water's level moved between two flights, each read off its own bank."""
    near = np.asarray(ndi.distance_transform_edt(~water_now)) * cell_m <= SAME_BODY_M
    water_then = (classes_then == lc.WATER) & near
    a = water_level(now, water_now, classes_now, cell_m)
    b = water_level(then_aligned, water_then, classes_then, cell_m) if water_then.any() else None
    if a is None or b is None:
        return None
    change = a.level_m - b.level_m
    return LevelChange(a.level_m, b.level_m, round(change, 3), abs(change) > lod_m)
