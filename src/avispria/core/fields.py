# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fields one by one on a farm: what each field holds (pure logic; app/fields_workflow.py reads
the maps, the fields drawn by hand, and writes the files).

From the land cover (core/landcover.py) on the analysis grid: the shares of green crop, crop in
flower (yellow: hue 70-105 degrees in CIE Lab, chroma over 40), bare or ploughed soil and water;
the crop height (median height above ground of its plants; rough below 0.3 m, the height model's
noise); and its state, named by colour alone: green crop, crop in flower, bare or ploughed,
flooded or mixed. Which crop it is cannot be told from colour: that is for a trained model
(BrODi).

The outlines are drawn by hand. Finding them from the orthophoto was tried (the ridges between
plots as thin straight lines that stand out, then a seeded watershed): it outlined clean ploughed
plots on a 250 m sample, but over a whole 35 ha survey only 12 of 527 outlines followed their
ridges; busy plots and faint grass ridges defeat colour rules. Field boundaries are a task for a
trained model.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from avispria.core import landcover as lc
from avispria.core.crowns import srgb_to_lab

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
                         _state(g, f, b, w), top))  # fmt: skip
    return out


def whole_farm(
    classes: NDArray[Any], rgb: NDArray[Any], height: NDArray[Any], cell_m: float
) -> Field | None:
    """The whole map read as one field: what the farm holds, with no field drawn."""
    labels = (classes != lc.NO_DATA).astype(np.int32)
    found = field_stats(labels, classes, rgb, height, cell_m)
    return found[0] if found else None
