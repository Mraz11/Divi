# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Buildings, roads and the 3-30-300 rule corrected by hand, already placed on the grid.

The app layer reads the steps (longitude/latitude, ``results/edits/``) and places them on the
analysis grid; this module applies them, in order, to the land cover and the road pieces. A step
that names a building or a road by a place where there is none is counted, not guessed.

* **Buildings**: draw a building (its area becomes one building), remove one (it becomes "tall,
  not a tree": a tank, a wall, a shed roof is a building and stays one), set its height (a
  measured height replaces the roof's median), mark its roof green or not green.
* **Roads**: draw a road (a line and a width: always a road, whatever its shape), remove one
  (it stays paved ground, counted as a yard).
* **3-30-300**: which buildings are homes (all, unless marked otherwise; homes can be added where
  there is no building), which places are green spaces (drawn ones count whatever their size;
  areas can be marked as not green space, e.g. a private lawn), the distance (300 m), the
  smallest green space (0.5 ha) and the canopy target (30 %).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage as ndi

from avispria.core.landcover import BUILDING, ROOF_GREEN, TALL_OTHER, LandCover, paint

BoolArray = NDArray[np.bool_]
Cell = tuple[int, int]


@dataclass(frozen=True)
class BuildingStep:
    kind: str  # draw, remove, height, green, not-green
    mask: BoolArray | None = None  # draw
    cell: Cell | None = None  # the others
    height_m: float | None = None  # height


@dataclass(frozen=True)
class RoadStep:
    kind: str  # draw, remove
    mask: BoolArray | None = None  # draw: the road's area (its line widened)
    width_m: float = 0.0
    cell: Cell | None = None  # remove


@dataclass(frozen=True)
class RuleInputs:
    reach_m: float = 300.0  # the "300": metres from a home to a green space
    min_green_m2: float = 5000.0  # the smallest green space counted (0.5 ha)
    canopy_target_pct: float = 30.0  # the "30": canopy cover of the neighbourhood
    not_homes: tuple[Cell, ...] = ()  # buildings that are not homes (by a place on them)
    homes: tuple[Cell, ...] = ()  # homes where the map has no building
    green: BoolArray | None = None  # green spaces drawn by hand
    not_green: BoolArray | None = None  # areas that are not (public) green space


@dataclass(frozen=True)
class SurfaceEdits:
    buildings: tuple[BuildingStep, ...] = ()
    roads: tuple[RoadStep, ...] = ()
    rule: RuleInputs = field(default_factory=RuleInputs)

    @property
    def any(self) -> bool:
        return bool(self.buildings or self.roads) or self.rule != RuleInputs()


@dataclass(frozen=True)
class BuildingEdits:
    cover: LandCover
    heights: dict[int, float]  # building id -> height set by hand
    counts: dict[str, int]


def _inside(cell: Cell | None, shape: tuple[int, ...]) -> bool:
    return cell is not None and 0 <= cell[0] < shape[0] and 0 <= cell[1] < shape[1]


def apply_buildings(cover: LandCover, steps: Sequence[BuildingStep]) -> BuildingEdits:
    """The land cover after the building steps, and the heights set by hand (by final id)."""
    counts = {"drawn": 0, "removed": 0, "heights": 0, "roofs": 0, "not_found": 0}
    heights: list[tuple[Cell, float]] = []
    for step in steps:
        if step.kind == "draw" and step.mask is not None:
            cover = paint(cover, [(step.mask, BUILDING)])
            counts["drawn"] += 1
            continue
        if not _inside(step.cell, cover.buildings.shape) or step.cell is None:
            counts["not_found"] += 1
            continue
        found = int(cover.buildings[step.cell])
        if found == 0:
            counts["not_found"] += 1
            continue
        if step.kind == "height" and step.height_m is not None:
            heights.append((step.cell, float(step.height_m)))
            counts["heights"] += 1
            continue
        classes, buildings = cover.classes.copy(), cover.buildings.copy()
        roof = buildings == found
        if step.kind == "remove":
            classes[roof] = TALL_OTHER
            buildings[roof] = 0
            counts["removed"] += 1
        elif step.kind == "green":
            classes[roof] = ROOF_GREEN
            counts["roofs"] += 1
        elif step.kind == "not-green":
            classes[roof & (classes == ROOF_GREEN)] = BUILDING
            counts["roofs"] += 1
        cover = paint(LandCover(classes, cover.confidence, buildings, cover.green), [])
    final = {}
    for cell, value in heights:
        found = int(cover.buildings[cell])
        if found:
            final[found] = value
    return BuildingEdits(cover, final, counts)


def homes(
    buildings: NDArray[np.int32],
    centres: Mapping[int, Cell],
    rule: RuleInputs,
) -> list[Cell]:
    """Where the homes are: the building centres, less those marked as not homes, plus homes
    added by hand."""
    shape = buildings.shape
    not_homes = {int(buildings[c]) for c in rule.not_homes if _inside(c, shape)} - {0}
    found = [cell for bid, cell in centres.items() if bid not in not_homes]
    return found + [c for c in rule.homes if _inside(c, shape)]


def green_spaces(green: BoolArray, cell_m: float, rule: RuleInputs) -> BoolArray:
    """The green spaces for the 300 m test: automatic ones of at least ``min_green_m2`` (after
    taking out the areas marked as not green space), plus the ones drawn by hand, any size."""
    if rule.not_green is not None:
        green = green & ~rule.not_green
    labels, n = ndi.label(green)
    big = np.zeros(green.shape, bool)
    if n:
        sizes = ndi.sum(np.ones_like(labels), labels, np.arange(1, n + 1)) * cell_m * cell_m
        big = np.isin(labels, np.flatnonzero(np.asarray(sizes) >= rule.min_green_m2) + 1)
    if rule.green is not None:
        big |= rule.green
    return big
