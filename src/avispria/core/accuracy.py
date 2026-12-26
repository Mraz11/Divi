# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How far the maps are from points measured on the ground (pure logic;
app/accuracy_workflow.py reads the points and the maps).

Checkpoints are points measured independently (GNSS RTK, a total station), not used to make
the maps. For each: the surface model's height minus the measured height (``dz``), and, where
the point's target was read off the orthophoto, the map position minus the measured one
(``dx``, ``dy``, metres east and north).

Reported, as the ASPRS Positional Accuracy Standards (2023) and the NSSDA ask: the root mean
square error vertically (RMSEz) and horizontally (RMSEx, RMSEy, RMSEr), the mean error (a bias:
often a different height reference, ellipsoid against geoid, rather than a poor map) and the
spread about it. The 95 % figures follow the NSSDA: 1.96 x RMSEz vertically and 1.7308 x RMSEr
horizontally (which assumes the errors east and north are alike). At least 20 checkpoints are
recommended; fewer give a rough figure. Heights should be checked on open, hard, flat ground: in
grass or crops the surface model is the top of the plants.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

MIN_POINTS = 20
Z95, R95 = 1.96, 1.7308
BIAS_NOTE_M = 0.1  # a mean height error larger than this is pointed out


@dataclass(frozen=True)
class Measured:
    name: str
    dz: float | None = None  # map height minus measured height (m); None: off the map
    dx: float | None = None  # map position minus measured position, east (m)
    dy: float | None = None  # ... north


@dataclass(frozen=True)
class Vertical:
    n: int
    mean_m: float
    sd_m: float
    rmse_m: float
    accuracy95_m: float
    worst_m: float  # the largest error, signed


@dataclass(frozen=True)
class Horizontal:
    n: int
    rmse_x_m: float
    rmse_y_m: float
    rmse_r_m: float
    accuracy95_m: float
    worst_m: float


@dataclass(frozen=True)
class Accuracy:
    vertical: Vertical | None
    horizontal: Horizontal | None
    notes: list[str] = field(default_factory=list)


def _rms(values: Sequence[float]) -> float:
    return math.sqrt(sum(v * v for v in values) / len(values))


def _vertical(dz: list[float]) -> Vertical | None:
    if not dz:
        return None
    mean = sum(dz) / len(dz)
    sd = math.sqrt(sum((v - mean) ** 2 for v in dz) / (len(dz) - 1)) if len(dz) > 1 else 0.0
    rmse = _rms(dz)
    worst: float = max(dz, key=abs)
    return Vertical(len(dz), round(mean, 4), round(sd, 4), round(rmse, 4),
                    round(Z95 * rmse, 4), round(worst, 4))  # fmt: skip


def _horizontal(pairs: list[tuple[float, float]]) -> Horizontal | None:
    if not pairs:
        return None
    rx, ry = _rms([p[0] for p in pairs]), _rms([p[1] for p in pairs])
    rr = math.hypot(rx, ry)
    worst = max(math.hypot(*p) for p in pairs)
    return Horizontal(len(pairs), round(rx, 4), round(ry, 4), round(rr, 4),
                      round(R95 * rr, 4), round(worst, 4))  # fmt: skip


def accuracy(points: Sequence[Measured]) -> Accuracy:
    """The vertical and horizontal accuracy of the maps at the checkpoints, with notes."""
    dz = [p.dz for p in points if p.dz is not None and math.isfinite(p.dz)]
    xy = [(p.dx, p.dy) for p in points if p.dx is not None and p.dy is not None]
    vertical, horizontal = _vertical(dz), _horizontal(xy)
    notes: list[str] = []
    if vertical is not None and abs(vertical.mean_m) > BIAS_NOTE_M:
        side = "higher" if vertical.mean_m > 0 else "lower"
        notes.append(
            f"The maps are on average {abs(vertical.mean_m):.2f} m {side} than the points: "
            "most often a different height reference (ellipsoid or geoid, or the takeoff "
            "height) rather than a poor map. The spread about it, "
            f"{vertical.sd_m:.2f} m, is what the map itself gets wrong."
        )
    used = max(len(dz), len(xy))
    if 0 < used < MIN_POINTS:
        notes.append(f"{used} checkpoints: fewer than {MIN_POINTS}, so these figures are rough.")
    off = sum(1 for p in points if p.dz is None and p.dx is None)
    if off:
        notes.append(f"{off} point{'s' if off != 1 else ''} outside the maps, left out.")
    return Accuracy(vertical, horizontal, notes)
