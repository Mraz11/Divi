# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The ground under a wide closed canopy, found from where the ground was seen."""

import numpy as np
import pytest

from avispria.core.forest_ground import (
    block_min,
    block_share,
    closed_canopy,
    coarse_factor,
    merge_engine,
    own_ground,
    roughness,
    span,
    upsample,
)

CELL = 0.5
N = 240  # 120 m x 120 m


def forest(gap: bool = False) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """A sloping field with a closed stand 70 m across in the middle (12 m, rough leaves):
    the surface, the true ground, and where the stand is."""
    rng = np.random.default_rng(3)
    rows, cols = np.mgrid[0:N, 0:N]
    ground = 50.0 + 0.02 * cols * CELL + 0.01 * rows * CELL
    stand = (abs(rows - N / 2) < 70) & (abs(cols - N / 2) < 70)
    dsm = np.where(stand, ground + 12.0 + rng.normal(0.0, 0.8, ground.shape), ground)
    if gap:  # a hole in the leaves down to the ground, 3 m across
        hole = (abs(rows - 100) < 3) & (abs(cols - 100) < 3)
        dsm = np.where(hole, ground, dsm)
    return dsm, ground, stand


def test_the_canopy_is_found_from_its_texture_alone() -> None:
    dsm, _, stand = forest()
    assert np.nanmedian(roughness(dsm, CELL)[stand]) > 0.5
    canopy = closed_canopy(dsm, CELL)
    assert canopy[stand].mean() > 0.95 and canopy[~stand].mean() < 0.05


def test_the_ground_under_a_wide_stand_is_spanned_from_the_open_ground() -> None:
    dsm, ground, stand = forest()
    own = own_ground(dsm, CELL, max_window_m=20.0)  # a filter far narrower than the stand
    error = np.abs(own.ground - ground)
    assert np.nanmax(error[stand]) < 0.3  # on a plane, the membrane is the plane
    assert own.seen[~stand].mean() > 0.9 and own.seen[stand].mean() < 0.02
    assert own.canopy[stand].mean() > 0.95
    assert own.coarse_m == pytest.approx(2.0)


def test_a_gap_down_to_the_ground_counts_as_seen() -> None:
    dsm, ground, _ = forest(gap=True)
    own = own_ground(dsm, CELL, max_window_m=20.0)
    assert own.seen[98:102, 98:102].any() and own.gaps_pct > 0
    assert abs(own.ground[100, 100] - ground[100, 100]) < 0.3


def test_water_is_never_seen_ground() -> None:
    dsm, _, _ = forest()
    water = np.zeros(dsm.shape, bool)
    water[:30, :30] = True
    own = own_ground(dsm, CELL, max_window_m=20.0, water=water)
    assert not own.seen[water].any()


def test_an_engine_ground_lying_on_the_canopy_is_replaced() -> None:
    dsm, ground, stand = forest()
    engine = np.where(stand, ground + 11.5, ground)  # SMRF took the treetops for the ground
    own = own_ground(dsm, CELL, max_window_m=20.0)
    merged, replaced, on_canopy = merge_engine(engine, own.ground, own.canopy, dsm)
    assert on_canopy > 60 and replaced[stand].mean() > 0.95 and not replaced[~stand].any()
    assert np.nanmax(np.abs(merged - ground)[stand]) < 0.3
    assert np.allclose(merged[~stand], engine[~stand])  # good open ground kept as it was


def test_an_engine_ground_a_little_off_is_blended_without_a_step() -> None:
    own = np.zeros((1, 5))
    engine = np.array([[0.0, 0.6, 1.0, 1.4, np.nan]])
    merged, replaced, _ = merge_engine(engine, own, np.zeros((1, 5), bool), np.ones((1, 5)))
    assert merged[0].tolist() == pytest.approx([0.0, 0.54, 0.5, 0.14, 0.0])
    assert replaced[0].tolist() == [False, False, False, True, True]


def test_span_meets_the_known_cells_and_fills_between() -> None:
    rows, cols = np.mgrid[0:20, 0:30]
    plane = 3.0 + 0.5 * rows - 0.25 * cols
    known = np.zeros(plane.shape, bool)
    known[[0, -1], :] = known[:, [0, -1]] = True
    assert np.allclose(span(plane, known), plane)  # a plane is the smoothest surface
    island = plane.copy()
    island[:, 14:16] = np.nan  # a piece cut off from every known cell
    known2 = known & (cols < 14)
    out = span(island, known2)
    assert np.allclose(out[:, 16:-1], np.median(plane[known2]))
    assert np.isnan(out[:, 14:16]).all()
    assert np.isnan(span(np.full((3, 3), np.nan), np.ones((3, 3), bool))).all()
    nothing = span(np.ones((3, 3)), np.zeros((3, 3), bool))
    assert np.allclose(nothing, 1.0)


def test_coarse_grids() -> None:
    values = np.arange(36, dtype=float).reshape(6, 6)
    values[0, 0] = np.nan
    low = block_min(values, 4)
    assert low.shape == (2, 2) and low[0, 0] == 1.0 and low[1, 1] == 28.0
    assert block_min(np.full((2, 2), np.nan), 2)[0, 0] != block_min(np.zeros((2, 2)), 2)[0, 0]
    share = block_share(np.eye(4, dtype=bool), 2)
    assert share.tolist() == [[0.5, 0.0], [0.0, 0.5]]
    up = upsample(np.array([[0.0, 2.0]]), 2, (2, 4))
    assert up[0].tolist() == pytest.approx([0.0, 0.5, 1.5, 2.0])
    assert np.isnan(upsample(np.full((2, 2), np.nan), 2, (4, 4))).all()
    assert upsample(np.array([[1.0, np.nan]]), 2, (2, 4))[0, 3] == 1.0
    assert upsample(np.ones((2, 2)), 1, (2, 2)).shape == (2, 2)
    assert coarse_factor(np.zeros((10, 10)), 0.5) == 4
    assert coarse_factor(np.zeros((3000, 3000), np.float32), 0.5) == 6  # big maps: coarser


def test_no_ground_at_all() -> None:
    with pytest.raises(ValueError, match="cell_m"):
        own_ground(np.zeros((4, 4)), 0.0)
    with pytest.raises(ValueError, match="empty"):
        own_ground(np.full((4, 4), np.nan), 0.5)
