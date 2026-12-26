# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rivers, canals, ponds and lakes one by one (pure logic; app/water_workflow.py writes the
files).

A water body is open water of at least ``MIN_WATER_M2`` with what it holds: low green inside it
(floating plants such as water hyacinth, or grass on a low char: colour and height cannot tell
them apart), bare chars and sandbars, and land on islands. A river or canal crosses the map's
edge on two sides or is at least five times longer than it is wide; the rest are ponds and
lakes. For each: open water, floating plants, chars, the shoreline (the banks; the map's edge
is not a shore), a river's width (area over half the shoreline), and its banks: tree canopy
within 10 m, all green within 30 m, and buildings and paving within 30 m.

Not measured: depth (photogrammetry does not see through water) and the water's own height (a
smooth surface gives the matching nothing to hold; the bank's foot stands in for the level)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage as ndi

from avispria.core import landcover as lc

MIN_WATER_M2 = 50.0
FLOAT_M = 0.5  # green inside the water lower than this floats (or is a low grassy char)
GREEN = (lc.GRASS, lc.SHRUB, lc.TREE)
BUILT = (lc.BUILDING, lc.ROOF_GREEN, lc.PAVED)
BARE = (lc.SOIL, lc.GROUND)


@dataclass(frozen=True)
class WaterBody:
    id: int
    kind: str  # "river or canal" or "pond or lake"
    water_m2: float
    floating_m2: float
    floating_pct: float  # of the water surface (open water and floating plants)
    char_m2: float
    island_m2: float
    shoreline_m: float
    width_m: float | None  # rivers and canals only
    trees_10_pct: float  # tree canopy within 10 m of the shore
    green_30_pct: float  # trees, shrubs, grass within 30 m
    built_30_pct: float  # buildings and paving within 30 m


@dataclass(frozen=True)
class Found:
    labels: NDArray[np.int32]  # each body, its chars and floating plants included; 0 elsewhere
    bodies: list[WaterBody]


def water_bodies(classes: NDArray[Any], height: NDArray[Any], cell_m: float) -> Found:
    water = classes == lc.WATER
    pieces, n = ndi.label(water)
    labels = np.zeros(classes.shape, np.int32)
    bodies: list[WaterBody] = []
    area = cell_m * cell_m
    low = np.nan_to_num(height, nan=0.0) < FLOAT_M
    for i in range(1, n + 1):
        own = pieces == i
        if own.sum() * area < MIN_WATER_M2:
            continue
        body = ndi.binary_fill_holes(own)
        inside = body & ~own
        floating = inside & np.isin(classes, GREEN) & low
        char = inside & np.isin(classes, BARE)
        k = len(bodies) + 1
        labels[body & (labels == 0)] = k
        bodies.append(_measure(k, body, own, floating, char, classes, cell_m))
    return Found(labels, bodies)


def _measure(k: int, body: NDArray[Any], own: NDArray[Any], floating: NDArray[Any],
             char: NDArray[Any], classes: NDArray[Any], cell_m: float) -> WaterBody:  # fmt: skip
    area = cell_m * cell_m
    shore_cells = body & ~ndi.binary_erosion(body, border_value=1)  # not the map's edge
    shoreline = float(shore_cells.sum()) * cell_m
    filled = float(body.sum()) * area
    sides = sum(bool((body & side).any()) for side in _sides(body.shape))
    width = filled / (shoreline / 2) if shoreline else 0.0
    river = sides >= 2 or (shoreline / 2 >= 5 * width > 0)
    away = np.asarray(ndi.distance_transform_edt(~body)) * cell_m

    def ring_pct(kinds: tuple[int, ...], reach: float) -> float:
        ring = (away > 0) & (away <= reach) & (classes != lc.NO_DATA)
        return round(
            100 * float((np.isin(classes, kinds) & ring).sum()) / max(int(ring.sum()), 1), 1
        )

    water_m2 = float(own.sum()) * area
    float_m2 = float(floating.sum()) * area
    char_m2 = float(char.sum()) * area
    return WaterBody(
        k,
        "river or canal" if river else "pond or lake",
        round(water_m2, 1),
        round(float_m2, 1),
        round(100 * float_m2 / max(water_m2 + float_m2, area), 1),
        round(char_m2, 1),
        round(filled - water_m2 - float_m2 - char_m2, 1),
        round(shoreline, 1),
        round(width, 1) if river else None,
        ring_pct((lc.TREE,), 10.0),
        ring_pct(GREEN, 30.0),
        ring_pct(BUILT, 30.0),
    )


def _sides(shape: tuple[int, ...]) -> list[NDArray[np.bool_]]:
    out = []
    for where in ((0, slice(None)), (-1, slice(None)), (slice(None), 0), (slice(None), -1)):
        side = np.zeros(shape, bool)
        side[where] = True
        out.append(side)
    return out
