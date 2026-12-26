# SPDX-FileCopyrightText: 2026 Divi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
import numpy as np

from avispria.core import landcover as lc
from avispria.core.planting import places_to_plant
from avispria.core.shade_value import shade_value

CELL = 1.0


def street() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """80 x 80 m at 1 m: a north-south road (x 38-42) in the sun, open grass either side."""
    classes = np.full((80, 80), lc.GRASS, np.uint8)
    classes[:, 38:43] = lc.PAVED
    roads = np.zeros((80, 80), bool)
    roads[:, 38:43] = True
    return classes, roads, np.zeros((80, 80))


def test_a_tree_west_of_a_street_shades_it_in_the_afternoon() -> None:
    _, roads, dsm = street()
    afternoon = [(45.0, 240.0), (35.0, 255.0)]  # sun in the south-west and west
    value = shade_value(dsm, roads, CELL, afternoon)
    west, east = value[40, 32], value[40, 48]  # 6 m either side of the road
    assert west > 0 and east == 0  # the afternoon shadow falls east, onto the road
    assert value[40, 10] == 0  # too far for its shadow to reach the road


def test_a_shaded_street_gains_nothing_from_another_tree() -> None:
    _, roads, dsm = street()
    dsm[:, 30:37] = 15.0  # a row of tall buildings west of the road: already in shade
    value = shade_value(dsm, roads, CELL, [(35.0, 255.0)])
    assert value[40, 44:50].max() == 0


def test_places_to_plant_put_afternoon_shade_on_the_street_first() -> None:
    classes, roads, dsm = street()
    value = shade_value(dsm, roads, CELL, [(45.0, 240.0), (35.0, 255.0)])
    spots = places_to_plant(classes, roads, None, CELL, shade=value)
    best = spots[0]
    assert best.col < 38 and best.shade_m2h is not None and best.shade_m2h > 0
    plain = places_to_plant(classes, roads, None, CELL)
    assert plain[0].shade_m2h is None
