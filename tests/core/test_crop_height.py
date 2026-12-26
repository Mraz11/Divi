# SPDX-FileCopyrightText: 2026 Divi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
import numpy as np
import pytest

from avispria.core import landcover as lc
from avispria.core.crop_height import (
    FROM_BARE_SOIL,
    FROM_GROUND,
    FROM_WATER,
    MIN_STABLE,
    align,
    crop_heights,
)


def _farm(n: int = 40) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Left half a field of crop 1.2 m tall on soil at 10 m; right half a road at 10 m."""
    classes = np.full((n, n), lc.SHRUB, dtype=np.uint8)
    classes[:, n // 2 :] = lc.PAVED
    labels = np.zeros((n, n), dtype=np.int32)
    labels[:, : n // 2] = 1
    dsm = np.full((n, n), 10.0)
    dsm[:, : n // 2] = 11.2
    return classes, labels, dsm


def test_a_bare_soil_surface_is_lined_up_on_what_does_not_change() -> None:
    classes, labels, dsm = _farm()
    rng = np.random.default_rng(1)
    ref = np.full(dsm.shape, 10.0) - 0.4 + rng.normal(0, 0.02, dsm.shape)  # flown 0.4 m lower
    a = align(dsm, ref, classes, labels)
    assert a.ok and a.cells == 800
    assert a.shift_m == pytest.approx(0.4, abs=0.01)
    assert 0.0 < a.lod_m < 0.1  # 95 % level of detection from the spread on the road


def test_without_enough_unchanged_ground_the_reference_is_used_as_it_is() -> None:
    classes, labels, dsm = _farm()
    classes[:, 20:] = lc.SHRUB  # no road
    a = align(dsm, np.full(dsm.shape, 9.0), classes, labels)
    assert not a.ok and a.shift_m == 0.0 and a.cells < MIN_STABLE
    assert "could not" in a.note


def test_crop_height_from_bare_soil_beats_the_height_above_a_hidden_ground() -> None:
    classes, labels, dsm = _farm()
    chm = np.full(dsm.shape, 0.2)  # the ground was taken on the crop top: too low
    ref = np.full(dsm.shape, 9.6)  # flown 0.4 m lower before planting
    a = align(dsm, ref, classes, labels)
    height, source = crop_heights(labels, classes, dsm, chm, ref, a)
    assert source == {1: FROM_BARE_SOIL}
    assert np.nanmedian(height[labels == 1]) == pytest.approx(1.2, abs=0.01)
    _, source = crop_heights(labels, classes, dsm, chm, None, None)
    assert source == {1: FROM_GROUND}


def test_a_flooded_paddy_is_measured_above_its_water() -> None:
    classes, labels, dsm = _farm()
    classes[:10, :20] = lc.WATER
    dsm[:10, :20] = 10.1  # the water's surface
    chm = np.full(dsm.shape, 0.0)
    height, source = crop_heights(labels, classes, dsm, chm, None, None)
    assert source == {1: FROM_WATER}
    crop = (labels == 1) & (classes == lc.SHRUB)
    assert np.nanmedian(height[crop]) == pytest.approx(1.1, abs=0.01)
    assert np.nanmin(height[labels == 1]) >= 0.0
