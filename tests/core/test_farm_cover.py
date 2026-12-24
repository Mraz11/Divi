# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Farmland: ploughed and harvested fields are bare soil, not paving."""

from __future__ import annotations

import numpy as np

from avispria.core import landcover as lc
from avispria.core.analyses import KEYS
from avispria.core.profiles import PROFILES

CELL = 0.5


def fields() -> tuple[np.ndarray, np.ndarray]:
    """120 m x 60 m of flat fields: grey ploughed soil, a green crop on the left third, and a
    6 m high house of 12 m x 12 m at the right with its yard."""
    height = np.zeros((120, 240))
    rgb = np.empty((120, 240, 3))
    rgb[:] = (118, 113, 108)  # grey alluvial soil, ploughed: neither green nor warm brown
    rgb[:, :80] = (70, 120, 45)  # a crop
    height[40:64, 200:224] = 6.0  # the house
    rgb[40:64, 200:224] = (160, 60, 50)  # a red tin roof
    return height, rgb


def test_grey_ground_on_a_farm_is_bare_soil_except_in_the_yards() -> None:
    height, rgb = fields()
    farm = lc.classify(height, CELL, PROFILES["farm"], rgb=rgb)
    cls = farm.classes
    assert (cls[:, :78] == lc.GRASS).mean() > 0.95
    far = cls[:, 90:170]  # ploughed fields, 15 m and more from the house
    assert (far == lc.SOIL).mean() > 0.95 and not (far == lc.PAVED).any()
    yard = cls[30:36, 205:220]  # 2 to 5 m from the house: a yard
    assert (yard == lc.PAVED).mean() > 0.9
    assert (cls[44:60, 204:220] == lc.BUILDING).mean() > 0.9


def test_in_a_town_grey_ground_is_still_paving() -> None:
    height, rgb = fields()
    town = lc.classify(height, CELL, PROFILES["urban"], rgb=rgb)
    assert (town.classes[:, 90:170] == lc.PAVED).mean() > 0.95


def test_town_measures_are_not_made_on_a_farm() -> None:
    farm = PROFILES["farm"]
    assert set(farm.not_here) == {"roads", "street_shade", "rule_3_30_300"}
    assert set(farm.not_here) <= set(KEYS)
    assert PROFILES["urban"].not_here == () and PROFILES["forest"].not_here == ()
