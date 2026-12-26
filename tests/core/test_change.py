# SPDX-FileCopyrightText: 2026 Divi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
import numpy as np
import pytest

from avispria.core import landcover as lc
from avispria.core.change import (
    LOWERED,
    MIN_STABLE,
    RAISED,
    align,
    height_change,
    stable_ground,
    transitions,
)

CELL = 0.5


def scene(seed: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """60 x 60 m: a road grid (unchanging) through rough ground, at 0.5 m."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:120, 0:120]
    surface = 5.0 + 0.02 * xx + np.sin(xx / 6.0) + np.cos(yy / 5.0)  # varied, so shifts show
    classes = np.full((120, 120), lc.GRASS, np.uint8)
    classes[(yy % 30 < 6) | (xx % 30 < 6)] = lc.PAVED
    return surface + rng.normal(0, 0.01, surface.shape), classes


def test_two_flights_are_lined_up_on_what_did_not_change() -> None:
    before, classes = scene()
    rng = np.random.default_rng(2)
    now = np.roll(before, (2, -3), axis=(0, 1)) + 0.4 + rng.normal(0, 0.01, before.shape)
    stable = stable_ground(classes, classes)
    a = align(now, before, stable, CELL)
    assert a.ok and a.cells >= MIN_STABLE
    assert (a.shift_rows, a.shift_cols) == (-2, 3)  # this flight drawn 1 m south, 1.5 m west
    assert a.dz_m == pytest.approx(0.4, abs=0.02)
    assert a.lod_m < 0.1  # 95 %: 1.96 times the spread left on the roads


def test_only_changes_above_the_level_of_detection_count() -> None:
    before, classes = scene()
    now = before + np.random.default_rng(3).normal(0, 0.02, before.shape)  # the second flight's
    now[10:20, 10:20] += 3.0  # a new shed
    now[60:80, 60:80] -= 1.0  # a bank washed away
    now[40:50, 40:50] += 0.01  # within the noise
    a = align(now, before, stable_ground(classes, classes), CELL)
    assert 0.03 < a.lod_m < 0.12
    change = height_change(now, before, a)
    assert (change.code[10:20, 10:20] == RAISED).all()
    assert (change.code[60:80, 60:80] == LOWERED).all()
    assert (change.code[40:50, 40:50] != 0).mean() < 0.2  # only noise beyond 95 % shows
    assert change.raised_m3 == pytest.approx(75.0, rel=0.05) and change.lowered_m3 > 95


def test_without_unchanging_ground_the_flights_are_not_compared() -> None:
    before, _ = scene()
    grass = np.full(before.shape, lc.TREE, np.uint8)
    a = align(before, before, stable_ground(grass, grass), CELL)
    assert not a.ok and "too little" in a.note


def test_what_turned_into_what() -> None:
    old = np.full((10, 10), lc.SOIL, np.uint8)
    new = old.copy()
    old[0:2, :] = lc.WATER
    new[0:1, :] = lc.WATER  # the river shrank by a row: 10 cells of new land
    new[5:7, :] = lc.WATER  # and ate two rows of bank
    old[8:10, 0:5] = lc.TREE  # 10 cells of trees gone
    dz = np.zeros((10, 10))
    dz[8:10, 0:5] = -8.0
    found = transitions(old, new, np.where(dz != 0, dz, np.nan), 1.0)
    assert found["water_to_land_m2"] == 10 and found["land_to_water_m2"] == 20
    assert found["trees_lost_m2"] == 10 and found["trees_gained_m2"] == 0


def test_rough_ground_needs_a_larger_change_than_a_road_before_it_counts() -> None:
    before, classes = scene()
    rng = np.random.default_rng(7)
    leafy = np.zeros(before.shape, bool)
    leafy[60:110, 60:110] = True  # crowns: the surface jumps from leaf to gap
    before = before + np.where(leafy, rng.normal(0, 0.4, before.shape), 0.0)
    now = before + rng.normal(0, 0.01, before.shape)
    now[leafy] += rng.normal(0, 0.4, int(leafy.sum()))  # the leaves moved, nothing grew
    now[8:20, 8:20] += 0.15  # a road raised a little: small, but on smooth ground
    stable = stable_ground(classes, classes)
    a = align(now, before, stable, CELL)
    uniform = height_change(now, before, a)
    local = height_change(now, before, a, stable)
    assert (uniform.code[leafy] != 0).mean() > 0.5  # one number: the leaves look like change
    assert (local.code[leafy] != 0).mean() < 0.1  # per place: they do not
    assert (local.code[8:20, 8:20] != 0).mean() > 0.9  # the road's 15 cm still counts
    assert local.lod is not None and np.nanmedian(local.lod[leafy]) > 5 * a.lod_m
