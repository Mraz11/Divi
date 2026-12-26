# SPDX-FileCopyrightText: 2026 Divi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
import numpy as np
import pytest

from avispria.core import landcover as lc
from avispria.core.water_level import MIN_BANK, level_change, water_level


def pond(level: float = 4.2, seed: int = 1) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """A round pond (radius 15 m) at 0.5 m: its banks rise 0.2 m a metre from the water."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:100, 0:100]
    r = np.hypot(yy - 50, xx - 50) * 0.5
    water = r <= 15
    classes = np.where(water, lc.WATER, lc.GRASS).astype(np.uint8)
    surface = level + np.maximum(r - 15, 0) * 0.2 + rng.normal(0, 0.02, r.shape)
    surface[water] = level + 0.3  # the engine's sheet over the water: not to be trusted
    return surface, water, classes


def test_the_level_is_read_off_the_foot_of_the_bank() -> None:
    surface, water, classes = pond()
    found = water_level(surface, water, classes, 0.5)
    assert found is not None and found.cells >= MIN_BANK
    assert found.level_m == pytest.approx(4.2, abs=0.1)  # not the sheet (4.5); a little high
    assert found.spread_m < 0.1


def test_a_pond_walled_by_trees_or_buildings_has_no_level() -> None:
    surface, water, classes = pond()
    classes[~water] = lc.TREE
    assert water_level(surface, water, classes, 0.5) is None


def test_two_flights_say_whether_the_water_rose_beyond_the_noise() -> None:
    now, water, classes = pond(4.7)
    then, _, _ = pond(4.2, seed=2)
    found = level_change(now, then, water, classes, classes, 0.5, lod_m=0.1)
    assert found is not None and found.change_m == pytest.approx(0.5, abs=0.1)
    assert found.beyond_noise
    same = level_change(then, pond(4.2, seed=3)[0], water, classes, classes, 0.5, lod_m=0.1)
    assert same is not None and not same.beyond_noise
