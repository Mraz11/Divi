# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Colours of two flights made comparable (pure logic; app/change_workflow.py reads the maps).

The same field photographed on two days looks different: the sun's height and the haze change
the light, the camera picks another exposure and white balance. A colour index computed on each
flight as it is changes with the light as much as with the plants. So the earlier flight's
colours are matched to this one's on what did not change (roads and roofs in both, the same
ground the heights are lined up on): for each band a straight line, earlier to now, fitted with
the worst-fitting tenth of the cells dropped and fitted again (relative radiometric normalisation
on pseudo-invariant features).

Then the green chromatic coordinate (green over the sum of the bands, the steadiest of the RGB
greenness measures under changing light) of the plants is compared. The spread of its difference
on the unchanging ground times 1.96 is the level of detection: smaller changes are not counted.
It is a colour change, not a diagnosis: a field greener than before may be a crop growing, weeds,
or a wetter soil between the rows; one paler, harvest, drought or disease alike.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

MIN_CELLS = 500
TRIM = 0.9  # keep this share of the best-fitting cells for the second fit
SAMPLE = 60_000
MAD_TO_SD, LOD_Z = 1.4826, 1.96


@dataclass(frozen=True)
class Match:
    ok: bool
    gains: tuple[float, float, float]  # now = gain x earlier + offset, per band (R, G, B)
    offsets: tuple[float, float, float]
    r2: tuple[float, float, float]
    cells: int
    note: str


@dataclass(frozen=True)
class GreenChange:
    dgcc: NDArray[np.float64]  # change of green share, percentage points; NaN within the noise
    lod: float  # 95 % level of detection (points)
    greener_m2: float
    paler_m2: float


def _line(x: NDArray[Any], y: NDArray[Any]) -> tuple[float, float, float]:
    """Least-squares line y = a x + b, refitted without the worst tenth; (a, b, r2)."""
    for _ in range(2):
        a, b = np.polyfit(x, y, 1)
        residual = np.abs(y - (a * x + b))
        keep = residual <= np.quantile(residual, TRIM)
        x, y = x[keep], y[keep]
    a, b = np.polyfit(x, y, 1)
    total = float(((y - y.mean()) ** 2).sum())
    r2 = 1.0 - float(((y - (a * x + b)) ** 2).sum()) / total if total > 0 else 0.0
    return float(a), float(b), r2


def fit_bands(now: NDArray[Any], then: NDArray[Any], stable: NDArray[Any]) -> Match:
    """The line per band from the earlier flight's colours to this one's, on ``stable``."""
    usable = stable & np.isfinite(now).all(axis=-1) & np.isfinite(then).all(axis=-1)
    usable &= (now.sum(axis=-1) > 0) & (then.sum(axis=-1) > 0)
    rows, cols = np.nonzero(usable)
    if rows.size < MIN_CELLS:
        nan3 = (math.nan, math.nan, math.nan)
        return Match(False, (1.0, 1.0, 1.0), (0.0, 0.0, 0.0), nan3, int(rows.size),
                     "too little unchanging ground (roads, roofs) to match the colours of the "
                     "two flights: colours not compared")  # fmt: skip
    if rows.size > SAMPLE:
        pick = np.random.default_rng(0).choice(rows.size, SAMPLE, replace=False)
        rows, cols = rows[pick], cols[pick]
    fits = [_line(then[rows, cols, k], now[rows, cols, k]) for k in range(3)]
    gains = tuple(round(f[0], 4) for f in fits)
    offsets = tuple(round(f[1], 2) for f in fits)
    r2 = tuple(round(f[2], 3) for f in fits)
    weak = min(r2) < 0.5
    note = (
        f"colours matched on {rows.size} cells of unchanging ground (fit r2 {min(r2):.2f} or "
        "better)" + (": a poor fit, read colour changes with care" if weak else "")
    )
    return Match(True, gains, offsets, r2, int(rows.size), note)  # type: ignore[arg-type]


def matched(then: NDArray[Any], m: Match) -> NDArray[np.float64]:
    """The earlier flight's colours as this flight's light would have shown them."""
    return np.asarray(then * np.array(m.gains) + np.array(m.offsets), dtype=np.float64)


def _gcc(rgb: NDArray[Any]) -> NDArray[np.float64]:
    total = rgb.sum(axis=-1)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.asarray(np.where(total > 0, rgb[..., 1] / total * 100.0, np.nan))


def green_change(
    now: NDArray[Any],
    then_matched: NDArray[Any],
    stable: NDArray[Any],
    plants: NDArray[Any],
    cell_m: float,
) -> GreenChange:
    """How the plants' share of green changed, beyond the noise left on unchanging ground."""
    diff = _gcc(now) - _gcc(then_matched)
    ground = diff[stable & np.isfinite(diff)]
    if ground.size < MIN_CELLS:
        return GreenChange(np.full(diff.shape, np.nan), math.nan, 0.0, 0.0)
    spread = float(np.median(np.abs(ground - np.median(ground))) * MAD_TO_SD)
    lod = LOD_Z * spread
    with np.errstate(invalid="ignore"):
        real = plants & np.isfinite(diff) & (np.abs(diff) > lod)
    kept = np.where(real, diff, np.nan)
    area = cell_m * cell_m
    return GreenChange(
        kept,
        round(lod, 2),
        round(float((kept > 0).sum()) * area, 1),
        round(float((kept < 0).sum()) * area, 1),
    )
