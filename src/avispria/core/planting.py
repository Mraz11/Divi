# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Places to plant a tree in a town (pure logic; app/planting_workflow.py writes the files).

A place is open ground (bare soil, grass, unknown ground, or paving: a pit is then needed) off
the road surface and ``EDGE_M`` in from the edge of the map, with room for a crown: at least
``BUILDING_CLEAR_M`` from a building and ``TREE_CLEAR_M`` from tree canopy, and ``ROOM_M`` of
open ground around it. Places are spread at
least ``SPACING_M`` apart and ranked: hot surfaces first (the heat rank, when made), then by a
road (street trees shade people), then near a building (shade on walls and windows); paving
counts a little against (a pit costs more). With the sun of the flight day, the street and wall
a grown tree would shade in the hot afternoon hours (core/shade_value.py) replaces "by a road"
and "near a building" as the main reason. A list to walk with, not a design: underground pipes
and cables, overhead lines, sight lines at junctions and ownership are not on the maps."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage as ndi

from avispria.core import landcover as lc

OPEN = (lc.SOIL, lc.GRASS, lc.GROUND, lc.PAVED)
SPACING_M = 8.0  # between two new trees
TREE_CLEAR_M = 5.0  # from existing canopy: a new crown needs its own sky
BUILDING_CLEAR_M = 3.0  # from a wall
ROOM_M = 1.0  # open ground all round the trunk (a pit of 2 m)
EDGE_M = 5.0  # from the edge of the map, where the maps are least sure
ROAD_M = 10.0  # "by a road": the kerb side of a street
BUILDING_NEAR_M = 15.0  # "near a building": its shade reaches the walls
LIMIT = 2000  # at most this many places, the best first


@dataclass(frozen=True)
class Spot:
    row: int
    col: int
    score: float
    by_road: bool
    near_building: bool
    paved: bool
    heat: float | None
    shade_m2h: float | None = None  # sunny street and wall it would shade (core/shade_value.py)


def places_to_plant(
    classes: NDArray[Any],
    roads: NDArray[Any],
    heat: NDArray[Any] | None,
    cell_m: float,
    shade: NDArray[Any] | None = None,
) -> list[Spot]:
    """The places, best first (see the module's text for the rules)."""
    ground = np.isin(classes, OPEN) & ~roads

    def far(mask: NDArray[Any]) -> NDArray[Any]:
        """Metres to the nearest cell of ``mask`` (inf without one)."""
        if not mask.any():
            return np.full(mask.shape, np.inf)
        return np.asarray(ndi.distance_transform_edt(~mask)) * cell_m

    to_tree, to_building = far(classes == lc.TREE), far(np.isin(classes, (lc.BUILDING,)))
    to_road, to_closed = far(roads), far(~ground)
    edge = np.pad(np.zeros(classes.shape, bool), 1, constant_values=True)
    to_edge = np.asarray(ndi.distance_transform_edt(~edge))[1:-1, 1:-1] * cell_m
    can = (ground & (to_tree >= TREE_CLEAR_M) & (to_building >= BUILDING_CLEAR_M)
           & (to_closed >= ROOM_M) & (to_edge >= EDGE_M))  # fmt: skip
    if not can.any():
        return []
    by_road, near = to_road <= ROAD_M, to_building <= BUILDING_NEAR_M
    hot = np.nan_to_num(heat, nan=0.5) if heat is not None else np.full(classes.shape, 0.5)
    paved = classes == lc.PAVED
    if shade is not None and float(np.nanmax(shade, initial=0.0)) > 0:
        useful = np.nan_to_num(shade, nan=0.0) / float(np.nanmax(shade))
        score = hot + useful + 0.1 * by_road + 0.1 * near - 0.2 * paved
    else:
        score = hot + 0.5 * by_road + 0.3 * near - 0.2 * paved
    rows, cols = np.nonzero(can)
    order = np.lexsort((cols, rows, -score[rows, cols]))  # best first; ties: top left
    rows, cols = rows[order], cols[order]
    step = SPACING_M / cell_m
    half = max(1.0, step / 2)  # the best cell of each half-spacing block stands for it
    blocks = (rows // half).astype(np.int64) * (classes.shape[1] + 1) + (cols // half)
    _, first = np.unique(blocks, return_index=True)
    keep = np.sort(first)  # still best first
    rows, cols = rows[keep], cols[keep]
    chosen: list[int] = []
    taken: dict[tuple[int, int], list[int]] = {}
    for i, (r, c) in enumerate(zip(rows, cols, strict=True)):
        key = (int(r // step), int(c // step))
        near_ones = [j for dr in (-1, 0, 1) for dc in (-1, 0, 1)
                     for j in taken.get((key[0] + dr, key[1] + dc), [])]  # fmt: skip
        if any(np.hypot(rows[j] - r, cols[j] - c) < step for j in near_ones):
            continue
        chosen.append(i)
        taken.setdefault(key, []).append(i)
        if len(chosen) >= LIMIT:
            break
    return [
        Spot(int(rows[i]), int(cols[i]), round(float(score[rows[i], cols[i]]), 3),
             bool(by_road[rows[i], cols[i]]), bool(near[rows[i], cols[i]]),
             bool(paved[rows[i], cols[i]]),
             None if heat is None else round(float(hot[rows[i], cols[i]]), 2),
             None if shade is None else round(float(shade[rows[i], cols[i]]), 1))
        for i in chosen
    ]  # fmt: skip
