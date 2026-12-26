# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A route that follows a corridor (a river, a road, a canal) instead of crossing it.

A corridor is a centre line and a width. Parallel lines over its whole area at one heading
would cross a winding river again and again in short strips, each with a turn. Here the centre
line is simplified into straight sections (vertices that move it by less than a quarter of the
width are dropped: the strip still covers the corridor), and each section is flown as its own
small block of lines parallel to it. A block runs past its section's ends by half the width (more
at a sharp bend), so the outer side of every bend is photographed too; the inner side is
photographed twice. Blocks are flown in order along the line, each starting at the end nearest
to where the last one finished.
"""

from __future__ import annotations

import itertools
import math

from shapely.geometry import LineString, Polygon

from avispria.core.geometry import LocalFrame, utm_crs_for
from avispria.core.grid import Strip, lawnmower

SIMPLIFY_SHARE = 0.25  # of the width: a wiggle smaller than this is flown straight
MAX_EXTEND = 2.0  # a section's block runs past its ends by at most this many widths


def sections(line: LineString, width_m: float) -> list[tuple[tuple[float, float], ...]]:
    """The straight sections of the centre line (local metres), in order."""
    simple = line.simplify(width_m * SIMPLIFY_SHARE, preserve_topology=False)
    pts = [(float(x), float(y)) for x, y in simple.coords]
    return [(a, b) for a, b in itertools.pairwise(pts) if math.dist(a, b) > 1e-6]


def _turn(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> float:
    """How far the line turns at ``b`` (radians, 0 = straight on)."""
    h1 = math.atan2(b[1] - a[1], b[0] - a[0])
    h2 = math.atan2(c[1] - b[1], c[0] - b[0])
    return abs((h2 - h1 + math.pi) % (2 * math.pi) - math.pi)


def _block(a: tuple[float, float], b: tuple[float, float], width: float,
           before: float, after: float) -> Polygon:  # fmt: skip
    length = math.dist(a, b)
    ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
    px, py = -uy * width / 2, ux * width / 2
    s = (a[0] - ux * before, a[1] - uy * before)
    e = (b[0] + ux * after, b[1] + uy * after)
    return Polygon(
        [(s[0] + px, s[1] + py), (e[0] + px, e[1] + py), (e[0] - px, e[1] - py),
         (s[0] - px, s[1] - py)]
    )  # fmt: skip


def _extend(turn: float, width: float) -> float:
    return min(width / 2 * max(1.0, math.tan(turn / 2)), MAX_EXTEND * width)


def _nearest_order(strips: list[Strip], here: tuple[float, float] | None) -> list[Strip]:
    """The block's strips in the order (and direction) that starts nearest ``here``."""
    if here is None or not strips:
        return strips

    def flipped(group: list[Strip]) -> list[Strip]:
        return [Strip(s.x1, s.y1, s.x0, s.y0) for s in group]

    options = [strips, strips[::-1], flipped(strips), flipped(strips[::-1])]
    return min(options, key=lambda g: math.dist(here, (g[0].x0, g[0].y0)))


def corridor_strips(
    line: LineString, width_m: float, line_spacing_m: float, overrun_m: float
) -> list[Strip]:
    """Survey lines along the corridor of ``line`` (local metres), ``width_m`` wide."""
    parts = sections(line, width_m)
    out: list[Strip] = []
    for i, (a, b) in enumerate(parts):
        before = 0.0 if i == 0 else _extend(_turn(parts[i - 1][0], a, b), width_m)
        after = 0.0 if i == len(parts) - 1 else _extend(_turn(a, b, parts[i + 1][1]), width_m)
        heading = math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) % 360.0
        block = lawnmower(_block(a, b, width_m, before, after), heading, line_spacing_m, overrun_m)
        here = (out[-1].x1, out[-1].y1) if out else None
        out += _nearest_order(block, here)
    return out


def lonlat_sections(
    points: tuple[tuple[float, float], ...], width_m: float
) -> list[tuple[tuple[float, float], ...]]:
    """``sections`` of a centre line given in longitude and latitude (sections in metres)."""
    frame = LocalFrame(utm_crs_for(points[0][0], points[0][1]))
    xs, ys = frame.to_local([p[0] for p in points], [p[1] for p in points])
    return sections(LineString(zip(xs.tolist(), ys.tolist(), strict=True)), width_m)
