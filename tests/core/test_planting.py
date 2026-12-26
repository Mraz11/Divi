# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
import itertools

import numpy as np

from avispria.core import landcover as lc
from avispria.core import planting as P


def street() -> tuple[np.ndarray, np.ndarray]:
    """60 m x 60 m at 0.5 m: a road along the top, a building, a tree, the rest open soil."""
    classes = np.full((120, 120), lc.SOIL, np.uint8)
    classes[:12, :] = lc.PAVED  # the road (6 m)
    roads = np.zeros_like(classes, bool)
    roads[:12, :] = True
    classes[60:100, 60:100] = lc.BUILDING  # 20 m x 20 m
    classes[20:32, 10:22] = lc.TREE  # a crown of 6 m
    return classes, roads


def test_places_are_open_ground_with_room_and_apart() -> None:
    classes, roads = street()
    spots = P.places_to_plant(classes, roads, None, 0.5)
    assert spots
    rc = np.array([(s.row, s.col) for s in spots])
    assert not roads[rc[:, 0], rc[:, 1]].any()  # not on the road
    assert np.isin(classes[rc[:, 0], rc[:, 1]], P.OPEN).all()
    for a, b in itertools.combinations(spots, 2):
        assert np.hypot(a.row - b.row, a.col - b.col) * 0.5 >= P.SPACING_M - 1e-9
    tree = np.argwhere(classes == lc.TREE)
    building = np.argwhere(classes == lc.BUILDING)
    for s in spots:
        assert np.hypot(*(tree - (s.row, s.col)).T).min() * 0.5 >= P.TREE_CLEAR_M
        assert np.hypot(*(building - (s.row, s.col)).T).min() * 0.5 >= P.BUILDING_CLEAR_M
    assert any(s.by_road for s in spots) and any(s.near_building for s in spots)
    edge = min(min(s.row, s.col, 119 - s.row, 119 - s.col) for s in spots) * 0.5
    assert edge >= P.EDGE_M - 0.5  # not on the uncertain edge of the map


def test_hot_places_by_roads_come_first() -> None:
    classes, roads = street()
    heat = np.zeros(classes.shape)
    heat[:, 60:] = 1.0  # the east half is hot
    spots = P.places_to_plant(classes, roads, heat, 0.5)
    best = spots[0]
    assert best.by_road and best.col >= 60 and best.heat == 1.0
    assert [s.score for s in spots] == sorted((s.score for s in spots), reverse=True)


def test_a_map_with_no_open_ground_has_no_places() -> None:
    classes = np.full((40, 40), lc.BUILDING, np.uint8)
    assert P.places_to_plant(classes, np.zeros((40, 40), bool), None, 0.5) == []
