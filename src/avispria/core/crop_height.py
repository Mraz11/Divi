# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Crop height measured from the right floor (pure logic; app/fields_workflow.py reads the
maps).

A closed crop hides its soil, so the ground model is laid on the crop's top and the height above
it comes out too low (often near zero). Three floors, best first:

- a bare-soil surface (``FROM_BARE_SOIL``): the surface model of a flight before planting or after
  harvest, lined up in height on what does not change between the flights (roads and roofs
  outside the fields, ``align``). Crop height = surface now - bare soil. The level of detection
  (95 %) is 1.96 times the spread of the difference on the unchanged ground: smaller heights
  cannot be told from noise.
- the water of a flooded paddy (``FROM_WATER``): where a field has open water, its surface is the
  floor; the height is above the water, not above the mud.
- the ground model (``FROM_GROUND``): what is left; fine for a young or thin crop with soil
  showing, too low under a closed one.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from avispria.core import landcover as lc

FROM_BARE_SOIL, FROM_WATER, FROM_GROUND = "bare soil", "water", "ground"
STABLE = (lc.PAVED, lc.BUILDING)  # what does not change between two flights
SOFT_STABLE = (lc.SOIL, lc.GROUND)  # outside the fields: second best (ploughing changes it)
MIN_STABLE = 200  # cells of unchanged ground needed to line the two surfaces up
MIN_WATER = 20  # cells of open water in a field for its surface to be the floor
WATER_SHARE = 0.05  # ... and at least this share of the field
MAD_TO_SD = 1.4826
LOD_Z = 1.96  # 95 %


@dataclass(frozen=True)
class Alignment:
    ok: bool
    shift_m: float  # added to the bare-soil surface to line it up with this flight
    spread_m: float  # robust sd of the difference on unchanged ground
    lod_m: float  # 95 % level of detection of a height from the two surfaces
    cells: int  # cells of unchanged ground used
    note: str


def align(
    dsm: NDArray[Any], ref: NDArray[Any], classes: NDArray[Any], labels: NDArray[Any]
) -> Alignment:
    """Line the bare-soil surface ``ref`` up with this flight's ``dsm`` in height, on roads and
    roofs outside the fields (bare ground outside them when there are too few)."""
    both = np.isfinite(dsm) & np.isfinite(ref) & (labels == 0)
    for kinds, what in ((STABLE, "roads and roofs"), (STABLE + SOFT_STABLE, "bare ground")):
        where = both & np.isin(classes, kinds)
        if int(where.sum()) >= MIN_STABLE:
            diff = (dsm - ref)[where]
            shift = float(np.median(diff))
            spread = float(np.median(np.abs(diff - shift)) * MAD_TO_SD)
            return Alignment(
                True,
                round(shift, 3),
                round(spread, 3),
                round(LOD_Z * spread, 3),
                int(where.sum()),
                f"lined up on {what} outside the fields",
            )
    return Alignment(
        False,
        0.0,
        float("nan"),
        float("nan"),
        int((both & np.isin(classes, STABLE + SOFT_STABLE)).sum()),
        "could not line the two surfaces up (too few roads, roofs or bare ground outside the "
        "fields): heights may carry the difference between the two flights",
    )


def crop_heights(
    labels: NDArray[Any],
    classes: NDArray[Any],
    dsm: NDArray[Any],
    chm: NDArray[Any],
    ref: NDArray[Any] | None,
    alignment: Alignment | None,
    *,
    water: bool = True,
) -> tuple[NDArray[np.float64], dict[int, str]]:
    """The height of each cell of each field above its best floor (NaN outside the fields), and
    which floor each field was measured from. ``water``: a field's open water may be its floor
    (not for the whole farm read as one, whose ponds and paddies lie at different levels)."""
    out = np.full(labels.shape, np.nan)
    source: dict[int, str] = {}
    floor = None
    if ref is not None:
        floor = ref + (alignment.shift_m if alignment is not None else 0.0)
    for i in (int(v) for v in np.unique(labels) if v > 0):
        inside = labels == i
        open_water = inside & (classes == lc.WATER) & np.isfinite(dsm)
        n_water = int(open_water.sum())
        with np.errstate(invalid="ignore"):
            if floor is not None:
                out[inside] = dsm[inside] - floor[inside]
                source[i] = FROM_BARE_SOIL
            elif water and n_water >= MIN_WATER and n_water >= WATER_SHARE * int(inside.sum()):
                out[inside] = dsm[inside] - float(np.median(dsm[open_water]))
                source[i] = FROM_WATER
            else:
                out[inside] = chm[inside]
                source[i] = FROM_GROUND
    with np.errstate(invalid="ignore"):
        return np.where(np.isfinite(out), np.maximum(out, 0.0), np.nan), source
