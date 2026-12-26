# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Zones of a town, drawn by hand (wards, campus blocks, streets of a neighbourhood): what each
holds, from the land cover (pure logic; app/zones_workflow.py reads the maps and writes files).

For each zone, and for the whole map read as one: its tree canopy, all green (grass, shrubs,
trees, green roofs), sealed surface (paving and roofs; green roofs are green, not sealed),
buildings, water and bare soil as shares of the zone; the median height of its buildings and of
its trees; and whether it meets the 30 of the 3-30-300 rule (tree canopy of 30 % or more)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from avispria.core import landcover as lc

GREEN = (lc.GRASS, lc.SHRUB, lc.TREE, lc.ROOF_GREEN)
SEALED = (lc.PAVED, lc.BUILDING)
BUILT = (lc.BUILDING, lc.ROOF_GREEN)
CANOPY_RULE_PCT = 30.0  # the 30 of 3-30-300


@dataclass(frozen=True)
class Zone:
    id: int
    area_m2: float
    canopy_pct: float
    green_pct: float
    sealed_pct: float
    buildings_pct: float
    water_pct: float
    bare_pct: float
    building_height_m: float | None
    tree_height_m: float | None
    meets_30: bool


def _median(values: NDArray[Any]) -> float | None:
    values = values[np.isfinite(values)]
    return round(float(np.median(values)), 1) if values.size else None


def zone_stats(
    labels: NDArray[Any], classes: NDArray[Any], height: NDArray[Any], cell_m: float
) -> list[Zone]:
    """What each zone (label 1..n; 0 outside) holds; zones without data are left out."""
    out = []
    for i in (int(v) for v in np.unique(labels) if v > 0):
        inside = (labels == i) & (classes != lc.NO_DATA)
        n = int(inside.sum())
        if n == 0:
            continue
        cls, hgt = classes[inside], height[inside]

        def pct(kinds: tuple[int, ...], cls: NDArray[Any] = cls, n: int = n) -> float:
            return round(100 * float(np.isin(cls, kinds).sum()) / n, 1)

        canopy = pct((lc.TREE,))
        out.append(Zone(i, round(n * cell_m * cell_m, 1), canopy, pct(GREEN), pct(SEALED),
                        pct(BUILT), pct((lc.WATER,)), pct((lc.SOIL,)),
                        _median(hgt[np.isin(cls, BUILT)]), _median(hgt[cls == lc.TREE]),
                        canopy >= CANOPY_RULE_PCT))  # fmt: skip
    return out


def whole_town(classes: NDArray[Any], height: NDArray[Any], cell_m: float) -> Zone | None:
    """The whole map read as one zone."""
    found = zone_stats((classes != lc.NO_DATA).astype(np.int32), classes, height, cell_m)
    return found[0] if found else None
