# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
import numpy as np

from avispria.core import landcover as lc
from avispria.core import zones as Z


def test_a_zone_says_how_green_and_how_sealed_it_is() -> None:
    classes = np.full((10, 10), lc.PAVED, np.uint8)
    classes[:, :3] = lc.TREE  # 30 %
    classes[:2, 3:] = lc.BUILDING  # 14 %
    classes[2:4, 3:] = lc.ROOF_GREEN  # 14 %: green, a building, not sealed
    classes[4:5, 3:] = lc.GRASS  # 7 %
    height = np.where(classes == lc.TREE, 9.0, np.where(classes == lc.BUILDING, 12.0, 0.0))
    height[2:4, 3:] = 6.0
    labels = np.ones((10, 10), np.int32)
    labels[9, :] = 2  # a second, small zone: one row of trees and paving
    zones = Z.zone_stats(labels, classes, height, 1.0)
    one = zones[0]
    assert (one.id, one.area_m2) == (1, 90.0)
    assert one.canopy_pct == round(100 * 27 / 90, 1)
    assert one.green_pct == round(100 * (27 + 14 + 7) / 90, 1)
    assert one.sealed_pct == round(100 * (14 + 28) / 90, 1)  # paving and roofs, not green roofs
    assert one.buildings_pct == round(100 * 28 / 90, 1)
    assert one.building_height_m == 9.0 and one.tree_height_m == 9.0  # medians
    assert one.meets_30 is True  # 30 % tree canopy
    assert zones[1].id == 2 and zones[1].meets_30 is True


def test_the_whole_town_is_one_zone_and_empty_maps_have_none() -> None:
    classes = np.full((4, 4), lc.PAVED, np.uint8)
    town = Z.whole_town(classes, np.zeros((4, 4)), 0.5)
    assert town is not None and town.area_m2 == 4.0 and town.sealed_pct == 100.0
    assert town.canopy_pct == 0.0 and town.meets_30 is False and town.tree_height_m is None
    assert Z.whole_town(np.zeros((4, 4), np.uint8), np.zeros((4, 4)), 0.5) is None
