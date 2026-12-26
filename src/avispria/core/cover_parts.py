# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Parts of the land cover found by their shape and colour (used by core/landcover.py).

* ``open_water``: water from colour alone. The 3D model over water is guesswork (water gives the
  matching nothing to hold on to), often a surface stretched across from the banks, so water is
  water whatever its height. Turbid water in South Asia is olive or brown, not blue: it is
  recognised by how *uniform* its colour is. Within 2.5 m its chromaticity hardly varies, where
  grass, crops, soil and crowns all vary. Grey (asphalt, concrete) and bright warm surfaces
  (soil, sand) are left out, and so is a piece standing above the ground around it (a roof).
  Grey water (silt-laden, or reflecting an overcast sky) looks like asphalt; it is told apart by
  the 3D model's failure over it: water gives the matching nothing to hold, so the engine
  stretches a smooth, level sheet across from the banks, where asphalt is matched like any
  surface and keeps its small roughness (``_unmatched``; set on test data, not yet on a grey
  river).
* ``plane_spread``: how far a surface is from a plane within 1.5 m: a roof face is smooth even
  where it slopes, leaves are not.
* ``elongated`` and ``bridges_and_crowns``: raised smooth pieces that are no building: long
  narrow ones (a road on an embankment or bridge, a wall), ones crossing water between paving
  on two sides (a bridge), small ones ringed by crowns or coloured like leaves in shade.
* ``pieces``: connected pieces of a class with their width and length, for outlines.

The thresholds are stated assumptions, set on one survey flight over forest, housing plots and a
canal; each is next to its constant.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage as ndi

from avispria.core.crowns import srgb_to_lab

FloatArray = NDArray[np.float64]
BoolArray = NDArray[np.bool_]

WATER_TEXTURE = 0.25  # chromaticity spread (x 100) within 2.5 m below this: as uniform as water
WATER_GREY = 0.025  # chromaticity this close to grey: asphalt or concrete, not water
WATER_MIN_M2 = 100.0  # smaller uniform patches are left to the other rules
WATER_RISE_M = 1.0  # a piece standing this much above the ground around it is a roof
WATER_DARK = 40.0  # brown and lighter than this (CIE L*): soil, not muddy water
UNMATCHED_SMOOTH_M = 0.005  # surface smoother than this within 1.5 m: interpolated, not matched
UNMATCHED_LEVEL_M = 0.3  # ... and level within this: a sheet stretched over water
RIM_CHROMA = 0.015  # the edge of a water piece: of its colour within this chromaticity
ELONGATED = 6.0  # a raised piece this many times longer than wide is no building ...
ELONGATED_MIN_M = 40.0  # ... if it is at least this long
BRIDGE_WIDTH_M = 3.0  # ... and wider than this it is a road on a bridge or embankment
IN_CANOPY_SHARE = 0.8  # a small raised piece this much ringed by tree crowns is a crown ...
IN_CANOPY_MAX_M2 = 100.0  # ... if smaller than this (dry or sunlit crowns look like roofs)
LEAFY_DARK, LEAFY_YELLOW, LEAFY_RED = 40.0, 5.0, 4.0  # dark olive (L*, b*, a*): leaves ...
LEAFY_BLACK = 15.0  # ... and so is a piece nearly black (L*): leaves in deep shade


def disc(radius_cells: int) -> BoolArray:
    r = max(1, radius_cells)
    yy, xx = np.mgrid[-r : r + 1, -r : r + 1]
    return np.asarray(yy * yy + xx * xx <= r * r)


def plane_spread(height: FloatArray, cell_m: float, window_m: float = 1.5) -> FloatArray:
    """Standard deviation of height about the best-fitting plane in a small window: a roof face
    is smooth even where it slopes (a pitched roof), leaves are not."""
    n = max(3, round(window_m / cell_m) | 1)
    u = np.arange(n, dtype=float) - n // 2
    ones = np.ones(n)

    def mean(values: FloatArray, along_x: FloatArray, along_y: FloatArray) -> FloatArray:
        x = ndi.correlate1d(values, along_x, axis=1, mode="nearest")
        return np.asarray(ndi.correlate1d(x, along_y, axis=0, mode="nearest") / (n * n))

    z, zz = mean(height, ones, ones), mean(height * height, ones, ones)
    uu = float((u * u).sum()) / n  # mean of u squared over the window
    bx, by = mean(height, u, ones) / uu, mean(height, ones, u) / uu
    residual = zz - z * z - (bx * bx + by * by) * uu
    return np.asarray(np.sqrt(np.clip(residual, 0.0, None)))


def _spread(values: FloatArray, size: int) -> FloatArray:
    mean = ndi.uniform_filter(values, size, mode="nearest")
    square = ndi.uniform_filter(values * values, size, mode="nearest")
    return np.asarray(np.sqrt(np.clip(square - mean * mean, 0.0, None)))


def _stands_up(piece: BoolArray, dsm: FloatArray, cell_m: float) -> bool | None:
    """Does ``piece`` stand above the surface 2 to 6 m around it? None: nothing around."""
    near = ndi.binary_dilation(piece, structure=disc(round(2.0 / cell_m)))
    ring = ndi.binary_dilation(piece, structure=disc(round(6.0 / cell_m))) & ~near
    inside, around = dsm[piece & np.isfinite(dsm)], dsm[ring & np.isfinite(dsm)]
    if around.size < 10:
        return None
    if inside.size == 0:
        return False
    return bool(np.median(inside) - np.median(around) > WATER_RISE_M)


def _unmatched(piece: BoolArray, dsm: FloatArray | None, cell_m: float) -> bool:
    """Is the surface over ``piece`` a level sheet the map engine stretched across (smooth and
    level: nothing matched there), as over water, rather than a surface it measured?"""
    if dsm is None:
        return False
    inner = ndi.binary_erosion(piece, structure=disc(round(2.0 / cell_m))) & np.isfinite(dsm)
    if inner.sum() < 10:
        return False
    filled = np.where(np.isfinite(dsm), dsm, float(np.nanmedian(dsm[inner])))
    spread = float(np.median(plane_spread(filled, cell_m)[inner]))
    low, high = np.percentile(dsm[inner], [5, 95])
    return spread < UNMATCHED_SMOOTH_M and float(high - low) < UNMATCHED_LEVEL_M


def open_water(rgb: FloatArray, cell_m: float, dsm: FloatArray | None = None) -> BoolArray:
    """Cells of open water, from the colour (8-bit RGB, NaN = no colour): see the module text.
    With ``dsm`` (same grid), pieces standing above the surface around them are left out."""
    total = np.sum(rgb, axis=-1)
    valid = np.isfinite(total) & (total > 0)
    if not valid.any():
        return np.zeros(total.shape, dtype=bool)
    safe = np.where(valid[..., None], rgb, 1.0)
    r, g = safe[..., 0] / safe.sum(axis=-1), safe[..., 1] / safe.sum(axis=-1)
    size = max(3, round(2.5 / cell_m) | 1)
    texture = np.hypot(_spread(r, size), _spread(g, size)) * 100
    lightness = srgb_to_lab(safe)[..., 0]
    grey = np.hypot(r - 1 / 3, g - 1 / 3) < WATER_GREY
    warm = (r - g > 0.03) & (lightness > WATER_DARK)  # soil; muddy water is darker
    uniform = valid & (texture < WATER_TEXTURE) & ~warm & (lightness < 75)
    water = np.zeros(total.shape, dtype=bool)
    for candidate, grey_water in ((uniform & ~grey, False), (uniform & grey, True)):
        if grey_water and dsm is None:
            break  # grey water needs the 3D model's failure to tell it from asphalt
        candidate = ndi.binary_opening(candidate, structure=disc(round(1.5 / cell_m)))
        labels, _ = ndi.label(candidate)
        for i, where in enumerate(ndi.find_objects(labels), start=1):
            if where is None:
                continue
            piece = labels == i
            if piece.sum() * cell_m * cell_m < WATER_MIN_M2:
                continue
            if dsm is not None and _stands_up(piece, dsm, cell_m) is not False:
                continue  # a roof, or nothing around to tell
            if grey_water and not _unmatched(piece, dsm, cell_m):
                continue  # matched like any surface: asphalt or concrete
            # the rim the texture window missed: of the same colour, up to 1.5 m out
            same = (np.abs(r - np.median(r[piece])) < RIM_CHROMA) & (
                np.abs(g - np.median(g[piece])) < RIM_CHROMA
            )
            rim = ndi.binary_dilation(piece, structure=disc(round(1.5 / cell_m))) & same & valid
            water |= piece | rim
    water = ndi.binary_closing(water, structure=disc(round(1.5 / cell_m)))
    holes = ndi.binary_fill_holes(water) & ~water  # floating weed, glare: small holes only
    labels, _ = ndi.label(holes)
    sizes = np.bincount(labels.ravel()) * cell_m * cell_m
    small = (sizes < WATER_MIN_M2)[labels] & holes
    return np.asarray((water | small) & valid)


@dataclass(frozen=True)
class Piece:
    """One connected piece of a class (a pond, a patch of bare soil), for its outline."""

    id: int
    area_m2: float
    width_m: float  # twice the median distance from its centre line to its edge
    length_m: float  # area / width


def pieces(
    mask: BoolArray, cell_m: float, min_m2: float = 25.0
) -> tuple[NDArray[np.int32], list[Piece]]:
    """The pieces of ``mask`` of at least ``min_m2`` (speckle smaller than 1 m opened away)."""
    clean = ndi.binary_opening(mask, structure=disc(max(1, round(0.5 / cell_m))))
    labels, n = ndi.label(clean)
    out = np.zeros(mask.shape, dtype=np.int32)
    found: list[Piece] = []
    if n == 0:
        return out, found
    distance = ndi.distance_transform_edt(clean) * cell_m
    ridge = clean & (distance >= ndi.maximum_filter(distance, size=3))
    for i, where in enumerate(ndi.find_objects(labels), start=1):
        if where is None:
            continue
        piece = labels[where] == i
        area = float(piece.sum()) * cell_m * cell_m
        if area < min_m2:
            continue
        on_ridge = distance[where][piece & ridge[where]]
        width = max(cell_m, 2.0 * float(np.median(on_ridge))) if on_ridge.size else cell_m
        kept = len(found) + 1
        out[where][piece] = kept
        found.append(Piece(kept, round(area, 1), round(width, 1), round(area / width, 1)))
    return out, found


def elongated(
    labels: NDArray[np.int32], cell_m: float
) -> tuple[NDArray[np.int32], NDArray[np.float64]]:
    """The labels of ``labels`` that are long and narrow (ELONGATED, ELONGATED_MIN_M), and
    their widths in metres."""
    if not labels.any():
        return np.zeros(0, dtype=np.int32), np.zeros(0)
    distance = ndi.distance_transform_edt(labels > 0) * cell_m
    ridge = (labels > 0) & (distance >= ndi.maximum_filter(distance, size=3))
    found: list[int] = []
    widths: list[float] = []
    for i, where in enumerate(ndi.find_objects(labels), start=1):
        if where is None:
            continue
        piece = labels[where] == i
        on_ridge = distance[where][piece & ridge[where]]
        width = max(cell_m, 2.0 * float(np.median(on_ridge))) if on_ridge.size else cell_m
        length = float(piece.sum()) * cell_m * cell_m / width
        if length >= ELONGATED * width and length >= ELONGATED_MIN_M:
            found.append(i)
            widths.append(width)
    return np.asarray(found, dtype=np.int32), np.asarray(widths, dtype=float)


def _ring_share(piece: BoolArray, of: BoolArray, cell_m: float) -> tuple[float, BoolArray]:
    """The share of the ring 1 to 3 m around ``piece`` that is ``of``, and the ring."""
    near = ndi.binary_dilation(piece, structure=disc(max(1, round(1.0 / cell_m))))
    ring = ndi.binary_dilation(piece, structure=disc(round(3.0 / cell_m))) & ~near
    return (float(of[ring].mean()) if ring.any() else 0.0), ring


def _leafy(lab: FloatArray) -> bool:
    """Leaves in shade or dull leaves, by the median colour (CIE Lab) of a piece: dark olive, or
    nearly black. Roofs are grey, red, rust, blue or white."""
    lightness, red, yellow = (float(v) for v in np.median(lab, axis=0))
    olive = lightness < LEAFY_DARK and yellow > LEAFY_YELLOW and red < LEAFY_RED
    return olive or lightness < LEAFY_BLACK


def bridges_and_crowns(
    labels: NDArray[np.int32],
    cell_m: float,
    road_like: BoolArray,
    water: BoolArray,
    crowns: BoolArray,
    lab: FloatArray | None = None,
) -> tuple[NDArray[np.int32], NDArray[np.int32]]:
    """Building pieces that are no building: (bridges, crowns).

    A bridge crosses water and meets ground-level paving on two sides far apart; a crown is a
    small raised piece almost wholly ringed by tree crowns (a sunlit or dry patch of leaves), or
    one whose colour (``lab``, CIE Lab) is that of leaves in shade."""
    bridge: list[int] = []
    crown: list[int] = []
    pad = round(4.0 / cell_m)
    for i, where in enumerate(ndi.find_objects(labels), start=1):
        if where is None:
            continue
        box = tuple(
            slice(max(0, s.start - pad), min(n, s.stop + pad))
            for s, n in zip(where, labels.shape, strict=True)
        )
        piece = labels[box] == i
        area = float(piece.sum()) * cell_m * cell_m
        share, ring = _ring_share(piece, crowns[box], cell_m)
        if area < IN_CANOPY_MAX_M2 and share >= IN_CANOPY_SHARE:
            crown.append(i)
            continue
        if lab is not None and _leafy(lab[box][piece]):
            crown.append(i)
            continue
        if not (ring & water[box]).any():
            continue
        sides, n = ndi.label(ring & road_like[box], structure=np.ones((3, 3)))
        if n < 2:
            continue
        sizes = ndi.sum(np.ones_like(sides), sides, np.arange(1, n + 1)) * cell_m * cell_m
        big = np.flatnonzero(sizes >= 5.0) + 1
        if big.size < 2:
            continue
        centres = np.array(ndi.center_of_mass(np.ones_like(sides), sides, big)) * cell_m
        rows, cols = np.nonzero(piece)
        extent = max(np.ptp(rows), np.ptp(cols)) * cell_m
        apart = max(
            float(np.hypot(*(a - b))) for k, a in enumerate(centres) for b in centres[k + 1 :]
        )
        if apart >= 0.5 * extent:
            bridge.append(i)
    return np.asarray(bridge, dtype=np.int32), np.asarray(crown, dtype=np.int32)


def drop_labels(labels: NDArray[np.int32], gone: NDArray[np.int32]) -> NDArray[np.int32]:
    """``labels`` without ``gone``, numbered 1..n again."""
    out = np.where(np.isin(labels, gone), 0, labels)
    ids = np.unique(out[out > 0])
    lookup = np.zeros(int(labels.max()) + 1, dtype=np.int32)
    lookup[ids] = np.arange(1, ids.size + 1, dtype=np.int32)
    return np.asarray(lookup[out], dtype=np.int32)
