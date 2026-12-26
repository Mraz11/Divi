# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
import numpy as np

from avispria.core import landcover as lc
from avispria.core import waterbodies as W


def riverside() -> tuple[np.ndarray, np.ndarray]:
    """100 m x 100 m at 1 m: a river 20 m wide across the map, with floating plants and a
    char in it; trees on the north bank, houses on the south bank; a pond of 10 m x 10 m."""
    classes = np.full((100, 100), lc.SOIL, np.uint8)
    classes[40:60, :] = lc.WATER
    classes[45:49, 10:30] = lc.GRASS  # floating plants, 80 m2
    classes[50:56, 60:76] = lc.SOIL  # a char, 96 m2
    classes[30:40, :50] = lc.TREE  # the north bank, half planted
    classes[62:70, 80:95] = lc.BUILDING  # houses close to the south bank
    classes[80:90, 10:20] = lc.WATER  # a pond
    height = np.where(classes == lc.TREE, 10.0, np.where(classes == lc.BUILDING, 6.0, 0.0))
    return classes, height


def test_a_river_and_a_pond_are_told_apart_and_measured() -> None:
    classes, height = riverside()
    found = W.water_bodies(classes, height, 1.0)
    river, pond = sorted(found.bodies, key=lambda b: -b.water_m2)
    assert river.kind == "river or canal" and pond.kind == "pond or lake"
    assert river.water_m2 == 2000 - 80 - 96 and pond.water_m2 == 100
    assert river.floating_m2 == 80 and river.floating_pct == round(100 * 80 / 1904, 1)
    assert river.char_m2 == 96
    assert river.width_m == 20.0 and pond.width_m is None  # the banks, not the map's edge
    assert river.shoreline_m >= 200
    assert river.trees_10_pct > 0 and river.built_30_pct > 0
    assert pond.trees_10_pct == 0 and pond.built_30_pct == 0
    assert found.labels[50, 5] == river.id and found.labels[52, 65] == river.id  # char inside
    assert found.labels[85, 15] == pond.id and found.labels[0, 0] == 0


def test_puddles_are_not_water_bodies() -> None:
    classes = np.full((50, 50), lc.SOIL, np.uint8)
    classes[10:15, 10:15] = lc.WATER  # 25 m2
    assert W.water_bodies(classes, np.zeros((50, 50)), 1.0).bodies == []


def test_a_river_is_measured_across_at_stations_along_it() -> None:
    classes, height = riverside()
    found = W.water_bodies(classes, height, 1.0)
    river = max(found.bodies, key=lambda b: b.water_m2)
    ours = [t for t in found.transects if t.body == river.id]
    assert len(ours) >= 3  # every 20 m, none where the circle reaches the map's edge
    assert all(abs(t.width_m - 20.0) <= 1.5 for t in ours)
    assert river.width_median_m is not None and abs(river.width_median_m - 20.0) <= 1.5
    for t in ours:  # across the river: north to south, ends on the banks
        (r0, c0), (r1, c1) = t.start, t.end
        assert abs(c0 - c1) < 2 and abs(abs(r1 - r0) - t.width_m) < 2
    pond = min(found.bodies, key=lambda b: b.water_m2)
    assert pond.width_median_m is None and not [t for t in found.transects if t.body == pond.id]


def test_a_widening_river_has_its_narrows_and_its_widths() -> None:
    classes = np.full((120, 200), lc.SOIL, np.uint8)
    for col in range(200):
        half = 5 + col * 10 // 200  # from 10 m to 30 m wide
        classes[60 - half : 60 + half, col] = lc.WATER
    found = W.water_bodies(classes, np.zeros(classes.shape), 1.0)
    (river,) = found.bodies
    assert river.width_p10_m is not None and river.width_p90_m is not None
    assert river.width_p10_m < river.width_median_m < river.width_p90_m
    assert river.width_p10_m >= 10 and river.width_p90_m <= 31
