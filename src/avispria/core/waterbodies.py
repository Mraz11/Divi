# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rivers, canals, ponds and lakes one by one (pure logic; app/water_workflow.py writes the
files).

A water body is open water of at least ``MIN_WATER_M2`` with what it holds: low green inside it
(floating plants such as water hyacinth, or grass on a low char: colour and height cannot tell
them apart), bare chars and sandbars, and land on islands. A river or canal crosses the map's
edge on two sides or is at least five times longer than it is wide; the rest are ponds and
lakes. For each: open water, floating plants, chars, the shoreline (the banks; the map's edge
is not a shore), a river's width (area over half the shoreline, and measured across at
stations every ``STATION_M`` along its middle line), and its banks: tree canopy within 10 m,
all green within 30 m, and buildings and paving within 30 m.

Not measured: depth (photogrammetry does not see through water) and the water's own height (a
smooth surface gives the matching nothing to hold; the bank's foot stands in for the level)."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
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
STATION_M = 20.0  # a river is measured across every this many metres along it
STEP = 0.5  # cells: the walk to each bank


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
    width_median_m: float | None = None  # rivers: across, bank to bank, at stations along it
    width_p10_m: float | None = None  # its narrows
    width_p90_m: float | None = None
    stations: int = 0


@dataclass(frozen=True)
class Transect:
    """A line across a river at one station, bank to bank (row, column in cells)."""

    body: int
    start: tuple[float, float]
    end: tuple[float, float]
    width_m: float


@dataclass(frozen=True)
class Found:
    labels: NDArray[np.int32]  # each body, its chars and floating plants included; 0 elsewhere
    bodies: list[WaterBody]
    transects: list[Transect] = field(default_factory=list)


def water_bodies(classes: NDArray[Any], height: NDArray[Any], cell_m: float) -> Found:
    water = classes == lc.WATER
    pieces, n = ndi.label(water)
    labels = np.zeros(classes.shape, np.int32)
    bodies: list[WaterBody] = []
    transects: list[Transect] = []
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
        measured = _measure(k, body, own, floating, char, classes, cell_m)
        if measured.width_m is not None:  # a river or canal
            rs, cs = ndi.find_objects(body.astype(np.int8))[0]
            r0, c0 = max(rs.start - 2, 0), max(cs.start - 2, 0)
            window = (slice(r0, rs.stop + 2), slice(c0, cs.stop + 2))
            across = [
                replace(
                    t, start=(t.start[0] + r0, t.start[1] + c0), end=(t.end[0] + r0, t.end[1] + c0)
                )
                for t in _transects(k, body[window], classes[window], cell_m)
            ]
            transects += across
            measured = _widths(measured, [t.width_m for t in across])
        bodies.append(measured)
    return Found(labels, bodies, transects)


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


def _widths(body: WaterBody, widths: list[float]) -> WaterBody:
    if not widths:
        return body
    p10, p50, p90 = (round(float(v), 1) for v in np.percentile(widths, [10, 50, 90]))
    return replace(body, width_median_m=p50, width_p10_m=p10, width_p90_m=p90,
                   stations=len(widths))  # fmt: skip


def _ridge(body: NDArray[Any], cell_m: float) -> tuple[NDArray[Any], NDArray[Any]]:
    """The middle line of a body: cells as far from both banks as their neighbours (within half
    a cell, so a river that widens keeps its middle), and their distance to the nearer bank."""
    dist = np.asarray(ndi.distance_transform_edt(body), dtype=float)
    near_max = ndi.maximum_filter(dist, size=3, mode="nearest")
    return body & (dist >= near_max - 0.5) & (dist * cell_m >= 2.0), dist


def _transects(k: int, body: NDArray[Any], classes: NDArray[Any], cell_m: float) -> list[Transect]:
    """Lines across the river every STATION_M along its middle, each at right angles to the
    middle line there, walked to the banks; none that runs off the map or into no data."""
    ridge, dist = _ridge(body, cell_m)
    rows, cols = np.nonzero(ridge)
    if rows.size < 2:
        return []
    points = np.column_stack([rows, cols]).astype(float)
    centre = points.mean(axis=0)
    axis = np.linalg.svd(points - centre, full_matrices=False)[2][0]
    order = np.argsort((points - centre) @ axis)
    spacing = STATION_M / cell_m
    picked: list[NDArray[Any]] = []
    out: list[Transect] = []
    for p in points[order]:
        if picked and np.min(np.hypot(*(np.array(picked) - p).T)) < spacing:
            continue
        picked.append(p)
        reach = max(float(dist[int(p[0]), int(p[1])]), 5.0 / cell_m)
        near = points[np.hypot(*(points - p).T) <= reach]
        if len(near) < 3:
            continue
        along = np.linalg.svd(near - near.mean(axis=0), full_matrices=False)[2][0]
        perp = np.array([-along[1], along[0]])
        a = _walk(p, perp, body, classes)
        b = _walk(p, -perp, body, classes)
        if a is None or b is None:
            continue
        out.append(Transect(k, (round(float(a[0]), 2), round(float(a[1]), 2)),
                            (round(float(b[0]), 2), round(float(b[1]), 2)),
                            round(float(np.hypot(*(a - b))) * cell_m, 1)))  # fmt: skip
    return out


def _walk(
    start: NDArray[Any], step: NDArray[Any], body: NDArray[Any], classes: NDArray[Any]
) -> NDArray[Any] | None:
    """From the middle towards one bank: where the body ends, or None off the map or into no
    data (that width cannot be measured)."""
    n_rows, n_cols = body.shape
    here = start.copy()
    while True:
        nxt = here + step * STEP
        r, c = round(nxt[0]), round(nxt[1])
        if not (0 <= r < n_rows and 0 <= c < n_cols) or classes[r, c] == lc.NO_DATA:
            return None
        if not body[r, c]:
            return here + step * STEP / 2
        here = nxt
