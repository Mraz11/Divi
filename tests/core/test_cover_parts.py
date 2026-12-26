# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Water from colour, roofs that may slope, and raised pieces that are no building."""

import numpy as np
import pytest

from avispria.core import landcover as lc
from avispria.core.cover_parts import (
    bridges_and_crowns,
    drop_labels,
    elongated,
    open_water,
    pieces,
    plane_spread,
)
from avispria.core.crowns import srgb_to_lab
from avispria.core.profiles import profile

CELL = 0.5
N = 120  # 60 m x 60 m


def field(seed: int = 1) -> np.ndarray:
    """Grass: green, and like every real surface not uniform within a couple of metres."""
    rng = np.random.default_rng(seed)
    rgb = np.empty((N, N, 3))
    rgb[:] = (110, 150, 70)
    return np.clip(rgb + rng.normal(0, 12, rgb.shape), 0, 255)


def pond(rgb: np.ndarray, colour: tuple[int, int, int]) -> tuple[np.ndarray, np.ndarray]:
    rows, cols = np.mgrid[0:N, 0:N]
    where = (abs(rows - 60) < 20) & (abs(cols - 60) < 30)  # 20 m x 30 m
    out = rgb.copy()
    out[where] = colour
    return out, where


def test_olive_and_muddy_water_is_found_by_its_uniform_colour() -> None:
    for colour in ((150, 154, 116), (68, 61, 48)):  # a turbid canal, a muddy pond
        rgb, where = pond(field(), colour)
        water = open_water(rgb, CELL)
        assert water[where].mean() > 0.95 and water[~where].mean() < 0.01


def test_grass_asphalt_soil_and_no_colour_are_not_water() -> None:
    assert not open_water(field(), CELL).any()
    for colour in ((115, 115, 120), (190, 145, 110), (207, 188, 174)):  # asphalt, soil, sand
        rgb, _ = pond(field(), colour)
        assert not open_water(rgb, CELL).any()
    assert not open_water(np.full((N, N, 3), np.nan), CELL).any()


def test_a_uniform_roof_standing_up_is_not_water() -> None:
    rgb, where = pond(field(), (68, 61, 48))
    dsm = np.where(where, 6.0, 0.0)
    assert not open_water(rgb, CELL, dsm).any()
    assert open_water(rgb, CELL, np.where(where, -1.0, 0.0))[where].mean() > 0.95  # lower
    small = np.zeros((N, N, 3))
    small[:] = (68, 61, 48)  # uniform everywhere, nothing around it to compare with
    assert not open_water(small, CELL, np.zeros((N, N))).any()


def test_a_small_island_is_filled_a_big_one_is_not() -> None:
    rgb, _ = pond(field(), (150, 154, 116))
    rows, cols = np.mgrid[0:N, 0:N]
    rgb[(abs(rows - 60) < 2) & (abs(cols - 50) < 2)] = (200, 30, 30)  # a buoy, 2 m
    big = (abs(rows - 60) < 8) & (abs(cols - 75) < 8)  # an island 8 m x 8 m
    rgb[big] = field(2)[big]
    water = open_water(rgb, CELL)
    assert water[60, 50] and water[big].mean() < 0.1


def test_a_sloping_roof_face_is_smooth_leaves_are_not() -> None:
    cols = np.mgrid[0:20, 0:20][1]
    roof = 3.0 + 0.4 * cols * CELL  # a pitched roof face, 22 degrees
    assert plane_spread(roof, CELL)[2:-2, 2:-2].max() < 1e-6
    leaves = roof + np.random.default_rng(0).normal(0, 0.5, roof.shape)
    assert np.median(plane_spread(leaves, CELL)) > 0.2


def test_pieces_and_their_shape() -> None:
    mask = np.zeros((40, 200), bool)
    mask[10:16, 10:190] = True  # 3 m x 90 m: a canal
    mask[30:32, 30:32] = True  # 1 m x 1 m: too small
    labels, found = pieces(mask, CELL)
    assert len(found) == 1 and found[0].width_m == pytest.approx(3.0, abs=0.6)
    assert found[0].length_m > 80 and labels.max() == 1
    assert pieces(np.zeros((5, 5), bool), CELL)[1] == []
    ids, widths = elongated(labels, CELL)
    assert ids.tolist() == [1] and widths[0] == pytest.approx(3.0, abs=0.6)
    assert elongated(np.zeros((4, 4), np.int32), CELL)[0].size == 0
    assert drop_labels(np.array([[1, 2, 3]], np.int32), np.array([2])).tolist() == [[1, 0, 2]]


def test_a_bridge_over_water_and_leaves_in_shade_are_no_buildings() -> None:
    rows, cols = np.mgrid[0:N, 0:N]
    water = (cols >= 50) & (cols < 70)
    deck = (abs(rows - 60) < 8) & (cols >= 46) & (cols < 74)  # the road crosses the canal
    road = (abs(rows - 60) < 8) & ~deck & ~water
    leaves = (abs(rows - 20) < 6) & (abs(cols - 20) < 6)
    labels = np.zeros((N, N), np.int32)
    labels[deck], labels[leaves] = 1, 2
    lab = np.zeros((N, N, 3))
    lab[:] = (55.0, 0.0, 0.0)  # grey
    lab[leaves] = (30.0, 1.0, 9.0)  # dark olive
    bridges, crowns = bridges_and_crowns(labels, CELL, road, water, np.zeros((N, N), bool), lab)
    assert bridges.tolist() == [1] and crowns.tolist() == [2]
    ringed = np.ones((N, N), bool)
    _, crowns = bridges_and_crowns(labels, CELL, road, water, ringed & (labels == 0))
    assert 2 in crowns.tolist()  # a small piece ringed by crowns
    one_side = road & (cols < 50)
    assert bridges_and_crowns(labels, CELL, one_side, water, np.zeros((N, N), bool))[0].size == 0


def test_the_land_cover_paves_a_raised_road_and_keeps_water() -> None:
    rows, cols = np.mgrid[0:N, 0:N]
    height = np.zeros((N, N))
    embankment = (abs(rows - 30) < 4) & (cols >= 5) & (cols < 115)  # 4 m wide, 55 m long, 3 m
    height[embankment] = 3.0
    rgb = field()
    rgb[embankment] = (120, 120, 125)
    rgb, where = pond(rgb, (150, 154, 116))
    height[where] = 4.0  # the surface over the water stretched from the banks
    water = open_water(rgb, CELL)
    cover = lc.classify(height, CELL, profile("forest"), rgb, water=water)
    assert (cover.classes[embankment & ~where] == lc.PAVED).mean() > 0.9
    assert (cover.classes[where] == lc.WATER).mean() > 0.95 and cover.buildings.max() == 0
    assert srgb_to_lab(np.array([[[255.0, 255, 255]]]))[0, 0, 0] == pytest.approx(100, abs=0.1)


def test_grey_water_is_found_where_the_3d_model_found_nothing_to_match() -> None:
    rng = np.random.default_rng(3)
    rgb, where = pond(field(), (118, 118, 116))  # grey, turbid with silt: like asphalt
    ground = rng.normal(0, 0.05, (N, N))  # grass: a real surface, never quite smooth
    interpolated = np.where(where, 0.0, ground)  # water: a level sheet stretched from the banks
    water = open_water(rgb, CELL, interpolated)
    assert water[where].mean() > 0.95 and water[~where].mean() < 0.01
    asphalt = np.where(where, rng.normal(0, 0.02, (N, N)), ground)  # matched, so not smooth
    assert not open_water(rgb, CELL, asphalt).any()
    sloping = np.where(where, np.mgrid[0:N, 0:N][1] * 0.05, ground)  # smooth but 3 m of slope
    assert not open_water(rgb, CELL, sloping).any()
