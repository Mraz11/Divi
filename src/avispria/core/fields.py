# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fields one by one on a farm: what each field holds (pure logic; app/fields_workflow.py reads
the maps, the fields drawn by hand, and writes the files).

From the land cover (core/landcover.py) on the analysis grid: the shares of green crop, crop in
flower (yellow: hue 70-105 degrees in CIE Lab, chroma over 40), bare or ploughed soil and water;
the crop height (median height above ground of its plants; rough below 0.3 m, the height model's
noise); and its state, named by colour alone: green crop, crop in flower, bare or ploughed,
flooded or mixed. Weak patches: blocks of 5 m clearly thinner or lower than the rest of
their own field (``weak_patches``), places to walk to. Which crop it is cannot be told from
colour: that is for a trained model (BrODi).

The outlines are drawn by hand. Finding them from the orthophoto was tried (the ridges between
plots as thin straight lines that stand out, then a seeded watershed): it outlined clean ploughed
plots on a 250 m sample, but over a whole 35 ha survey only 12 of 527 outlines followed their
ridges; busy plots and faint grass ridges defeat colour rules. Field boundaries are a task for a
trained model.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage as ndi

from avispria.core import landcover as lc
from avispria.core.crowns import srgb_to_lab

OVER_WATER_PCT = 30.0  # a field this much under water: its crop stands in water (a paddy)
PLANTS = (lc.GRASS, lc.SHRUB)  # on a farm, crops taller than 0.3 m are in the shrub class
YELLOW_HUE = (70.0, 105.0)  # degrees in CIE Lab
YELLOW_CHROMA = 40.0
STATE_SHARE = 60.0  # % of a field for it to be named after one thing
FLOWER_SHARE = 30.0  # % in flower for "crop in flower"


@dataclass(frozen=True)
class Field:
    id: int
    area_m2: float
    green_pct: float  # green crop, not in flower
    flowering_pct: float
    bare_pct: float
    water_pct: float
    trees_pct: float  # tree canopy, buildings and other tall things in the field
    crop_height_m: float | None  # the median height of its plants
    state: str
    crop_top_m: float | None = None  # the top of the crop: 90th percentile of plant height
    over_water: bool = False  # standing in water (30 % or more): heights are above the water
    height_from: str = "ground"  # the floor of its crop height (core/crop_height.py)


def _yellow(rgb: NDArray[Any]) -> NDArray[np.bool_]:
    lab = srgb_to_lab(rgb.astype(float))
    hue = np.degrees(np.arctan2(lab[..., 2], lab[..., 1]))
    chroma = np.hypot(lab[..., 1], lab[..., 2])
    return (hue >= YELLOW_HUE[0]) & (hue <= YELLOW_HUE[1]) & (chroma > YELLOW_CHROMA)


def _state(green: float, flowering: float, bare: float, water: float) -> str:
    if flowering >= FLOWER_SHARE:
        return "crop in flower"
    for share, name in ((green, "green crop"), (bare, "bare or ploughed"), (water, "flooded")):
        if share >= STATE_SHARE:
            return name
    return "mixed"


def field_stats(
    labels: NDArray[Any],
    classes: NDArray[Any],
    rgb: NDArray[Any],
    height: NDArray[Any],
    cell_m: float,
) -> list[Field]:
    """What each field of ``labels`` holds (0: no field), all on the analysis grid."""
    yellow = _yellow(rgb)
    plant = np.isin(classes, PLANTS)
    out = []
    for i in (int(v) for v in np.unique(labels) if v > 0):
        inside = labels == i
        cls = classes[inside]
        n = int(np.count_nonzero(cls != lc.NO_DATA))
        if n == 0:
            continue

        def pct(mask: NDArray[Any], n: int = n) -> float:
            return round(float(np.count_nonzero(mask)) / n * 100, 1)

        flower = plant[inside] & yellow[inside]
        green = plant[inside] & ~yellow[inside]
        tall_things = np.isin(cls, (lc.TREE, lc.BUILDING, lc.ROOF_GREEN, lc.TALL_OTHER))
        tall = height[inside][plant[inside]]
        tall = tall[np.isfinite(tall)]
        g, f, b, w = pct(green), pct(flower), pct(cls == lc.SOIL), pct(cls == lc.WATER)
        middle, top = (
            (round(float(np.median(tall)), 1), round(float(np.percentile(tall, 90)), 1))
            if tall.size
            else (None, None)
        )
        out.append(Field(i, round(n * cell_m * cell_m, 1), g, f, b, w, pct(tall_things), middle,
                         _state(g, f, b, w), top, w >= OVER_WATER_PCT))  # fmt: skip
    return out


def whole_farm(
    classes: NDArray[Any], rgb: NDArray[Any], height: NDArray[Any], cell_m: float
) -> Field | None:
    """The whole map read as one field: what the farm holds, with no field drawn."""
    labels = (classes != lc.NO_DATA).astype(np.int32)
    found = field_stats(labels, classes, rgb, height, cell_m)
    return found[0] if found else None


THIN, LOW = 1, 2  # why a patch is weak (bits: 3 is both)
BLOCK_M = 5.0  # a field is read in blocks of 5 m
MIN_BLOCKS = 2  # a patch is at least two blocks together (50 m2): one is noise
THIN_GAP = 0.30  # plant cover this far below the field's own (0.3 = 30 points)
LOW_SHARE = 0.5  # a crop under half the field's own height ...
LOW_FROM_M = 0.3  # ... where the field's crop is at least this tall (below: the height noise)


@dataclass(frozen=True)
class WeakPatches:
    mask: NDArray[np.uint8]  # THIN, LOW or both, in the cells of the weak patches
    pct: dict[int, float]  # each field's share in weak patches


def weak_patches(
    labels: NDArray[Any], classes: NDArray[Any], height: NDArray[Any], cell_m: float
) -> WeakPatches:
    """Places in a field clearly thinner (less plant cover) or lower than the rest of that same
    field, read in blocks of 5 m: a guide for where to walk, not a diagnosis. Bare and flooded
    fields (plants under 30 %) have none."""
    mask = np.zeros(labels.shape, np.uint8)
    pct: dict[int, float] = {}
    k = max(1, round(BLOCK_M / cell_m))
    plant = np.isin(classes, PLANTS)
    for i in (int(v) for v in np.unique(labels) if v > 0):
        inside = labels == i
        rows, cols = np.nonzero(inside)
        pct[i] = 0.0
        if plant[inside].mean() < 0.3:
            continue
        r0, c0 = rows.min(), cols.min()
        r1 = r0 + -(-(rows.max() + 1 - r0) // k) * k
        c1 = c0 + -(-(cols.max() + 1 - c0) // k) * k
        why = _blocks(inside, plant, height, (r0, r1, c0, c1), k)
        cells = np.kron(why, np.ones((k, k), np.uint8))
        r1, c1 = min(r1, labels.shape[0]), min(c1, labels.shape[1])
        mask[r0:r1, c0:c1] |= np.where(inside[r0:r1, c0:c1], cells[: r1 - r0, : c1 - c0], 0)
        pct[i] = round(100 * float((mask[inside] > 0).mean()), 1)
    return WeakPatches(mask, pct)


def _blocks(
    inside: NDArray[Any], plant: NDArray[Any], height: NDArray[Any],
    box: tuple[int, int, int, int], k: int,
) -> NDArray[np.uint8]:  # fmt: skip
    """Why each block of one field is weak (0: it is not)."""
    r0, r1, c0, c1 = box
    pad = ((0, max(0, r1 - inside.shape[0])), (0, max(0, c1 - inside.shape[1])))
    ins = np.pad(inside, pad)[r0:r1, c0:c1]
    pla = np.pad(plant, pad)[r0:r1, c0:c1] & ins
    hgt = np.where(pla, np.pad(height, pad, constant_values=np.nan)[r0:r1, c0:c1], np.nan)
    nr, nc = (r1 - r0) // k, (c1 - c0) // k

    def blocks(a: NDArray[Any]) -> NDArray[Any]:
        return a.reshape(nr, k, nc, k).swapaxes(1, 2).reshape(nr, nc, k * k)

    n_in = blocks(ins).sum(axis=2)
    kept = n_in >= k * k / 2  # blocks mostly in the field
    share = np.where(kept, blocks(pla).sum(axis=2) / np.maximum(n_in, 1), np.nan)
    with np.errstate(all="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        tall = np.nanmedian(blocks(hgt), axis=2)
    tall = np.where(kept, tall, np.nan)
    why = np.zeros((nr, nc), np.uint8)
    why[kept & (share < np.nanmedian(share) - THIN_GAP)] |= THIN
    own = float(np.nanmedian(tall)) if np.isfinite(tall).any() else 0.0
    if own >= LOW_FROM_M:
        why[kept & np.isfinite(tall) & (tall < LOW_SHARE * own)] |= LOW
    groups, n = ndi.label(why > 0)
    sizes = np.bincount(groups.ravel(), minlength=n + 1)
    why[sizes[groups] < MIN_BLOCKS] = 0
    return why
