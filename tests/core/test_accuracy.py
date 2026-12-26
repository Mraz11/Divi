# SPDX-FileCopyrightText: 2026 Divi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
import math

import pytest

from avispria.core.accuracy import MIN_POINTS, Measured, accuracy


def test_heights_against_the_ground_give_bias_spread_and_rmse() -> None:
    found = accuracy([Measured(f"p{i}", dz=0.5 + d) for i, d in enumerate([-0.1, 0.1] * 10)])
    v = found.vertical
    assert v is not None and v.n == 20
    assert v.mean_m == pytest.approx(0.5) and v.sd_m == pytest.approx(0.1026, abs=1e-3)
    assert v.rmse_m == pytest.approx(math.sqrt(0.5**2 + 0.1**2), abs=1e-3)
    assert v.accuracy95_m == pytest.approx(1.96 * v.rmse_m, abs=1e-3)
    assert "0.50 m higher" in found.notes[0]  # a datum or height-offset issue, said plainly
    assert found.horizontal is None


def test_positions_read_off_the_orthophoto_give_the_horizontal_error() -> None:
    points = [Measured(f"p{i}", dx=0.03, dy=-0.04) for i in range(5)]
    h = accuracy(points).horizontal
    assert h is not None and h.n == 5
    assert h.rmse_x_m == pytest.approx(0.03) and h.rmse_y_m == pytest.approx(0.04)
    assert h.rmse_r_m == pytest.approx(0.05) and h.accuracy95_m == pytest.approx(
        1.7308 * 0.05, abs=1e-3
    )


def test_few_points_and_points_off_the_map_are_said() -> None:
    found = accuracy([Measured("a", dz=0.1), Measured("b", dz=-0.1), Measured("c")])
    assert found.vertical is not None and found.vertical.n == 2
    assert any(f"fewer than {MIN_POINTS}" in n for n in found.notes)
    assert any("1 point" in n and "outside" in n for n in found.notes)
    assert accuracy([]).vertical is None
