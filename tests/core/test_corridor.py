# SPDX-FileCopyrightText: 2026 Divi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
import math

from shapely.geometry import LineString, Point

from avispria.core.corridor import corridor_strips, sections


def _covered(strips, line: LineString, width: float, spacing: float) -> float:
    """Share of points inside the corridor that lie within half a spacing of some strip."""
    lines = [LineString([(s.x0, s.y0), (s.x1, s.y1)]) for s in strips]
    area = line.buffer(width / 2, cap_style="flat")
    minx, miny, maxx, maxy = area.bounds
    inside = hits = 0
    for i in range(60):
        for j in range(60):
            p = Point(minx + (maxx - minx) * i / 59, miny + (maxy - miny) * j / 59)
            if area.contains(p):
                inside += 1
                hits += any(seg.distance(p) <= spacing / 2 + 0.01 for seg in lines)
    return hits / inside


def test_a_straight_corridor_is_flown_along_its_length() -> None:
    line = LineString([(0, 0), (0, 400)])  # 400 m due north
    strips = corridor_strips(line, 60.0, 25.0, 10.0)
    assert len(strips) == 3  # 60 m wide at 25 m apart
    for s in strips:
        assert abs(s.x0 - s.x1) < 1e-6  # along the line, not across
        assert s.length >= 400
    assert all(abs(s.x0) <= 30 for s in strips)
    assert strips[0].y1 > strips[0].y0 and strips[1].y1 < strips[1].y0  # there and back


def test_a_bend_is_covered_on_its_outer_side_and_flown_section_by_section() -> None:
    line = LineString([(0, 0), (0, 300), (250, 450)])  # turns right by about 59 degrees
    assert len(sections(line, 40.0)) == 2
    strips = corridor_strips(line, 40.0, 15.0, 5.0)
    assert _covered(strips, line, 40.0, 15.0) > 0.99
    ends = [(s.x1, s.y1) for s in strips]
    starts = [(s.x0, s.y0) for s in strips]
    hops = [math.dist(a, b) for a, b in zip(ends, starts[1:], strict=False)]
    assert max(hops) < 120  # the next section starts near where the last one ended


def test_a_winding_river_is_simplified_into_few_sections() -> None:
    wiggly = LineString([(x, 3 * math.sin(x / 7)) for x in range(0, 500, 5)])  # +-3 m wiggles
    assert len(sections(wiggly, 60.0)) == 1  # within a quarter of the width: one straight run
