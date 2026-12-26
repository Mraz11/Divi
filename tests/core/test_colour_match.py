# SPDX-FileCopyrightText: 2026 Divi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
import numpy as np
import pytest

from avispria.core.colour_match import MIN_CELLS, fit_bands, green_change, matched


def flights(seed: int = 1) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The same place twice: the second flight brighter and warmer (sun, exposure)."""
    rng = np.random.default_rng(seed)
    then = rng.uniform(30, 200, (80, 80, 3))
    gain, offset = np.array([1.3, 1.15, 1.0]), np.array([8.0, 4.0, -2.0])
    now = then * gain + offset + rng.normal(0, 1.0, then.shape)
    stable = np.zeros((80, 80), bool)
    stable[:, :30] = True  # roads and roofs
    return now, then, stable


def test_the_earlier_colours_are_matched_to_this_flight_on_what_did_not_change() -> None:
    now, then, stable = flights()
    m = fit_bands(now, then, stable)
    assert m.ok and m.cells >= MIN_CELLS
    assert m.gains == pytest.approx((1.3, 1.15, 1.0), abs=0.02)
    assert m.offsets == pytest.approx((8.0, 4.0, -2.0), abs=1.5)
    assert min(m.r2) > 0.99
    assert np.abs(matched(then, m) - now).mean() < 2.0


def test_a_field_that_greened_is_told_from_a_change_of_light() -> None:
    now, then, stable = flights()
    now[40:60, 40:60, 1] *= 1.5  # this patch really greened
    plants = np.zeros((80, 80), bool)
    plants[30:, 30:] = True
    m = fit_bands(now, then, stable)
    found = green_change(now, matched(then, m), stable, plants, 0.5)
    assert (found.dgcc[40:60, 40:60] > 0).mean() > 0.95
    rest = found.dgcc[30:40, 30:80]
    assert np.isnan(rest).mean() > 0.8  # unchanged plants: within the level of detection
    assert found.greener_m2 == pytest.approx(100.0, abs=30) and found.lod > 0  # 5 % noise past 95 %


def test_too_little_unchanging_ground_is_said() -> None:
    now, then, _ = flights()
    m = fit_bands(now, then, np.zeros((80, 80), bool))
    assert not m.ok and "too little" in m.note
