# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Colour indices that mean something to a person: units, ranks and a plain guide each."""

import numpy as np


def test_green_cover_is_the_share_of_plants_around_each_place() -> None:
    from avispria.core.indices import green_cover

    mask = np.zeros((20, 20), bool)
    mask[:, :10] = True  # the west half is plants
    cover = green_cover(mask, 1.0)  # within 5 m around each cell
    assert cover[10, 2] == 100.0 and cover[10, 17] == 0.0
    assert 30 < cover[10, 10] < 70  # on the edge: part plants
    assert cover.min() >= 0 and cover.max() <= 100


def test_greenness_ranks_plants_against_the_other_plants_of_the_flight() -> None:
    from avispria.core.indices import greenness_rank

    rgb = np.zeros((1, 4, 3))
    rgb[0, 0] = (90, 120, 60)  # pale green
    rgb[0, 1] = (40, 150, 40)  # deep green
    rgb[0, 2] = (60, 135, 50)  # in between
    rgb[0, 3] = (120, 100, 80)  # soil
    mask = np.array([[True, True, True, False]])
    rank = greenness_rank(rgb, mask)
    assert rank[0, 1] == 100.0 and rank[0, 0] == 0.0 and rank[0, 2] == 50.0
    assert np.isnan(rank[0, 3])  # not a plant: no greenness rank


def test_every_index_has_a_plain_guide() -> None:
    from avispria.core.indices import GUIDE, INDICES, MAIN

    assert set(GUIDE) == set(INDICES) | {"green_cover", "greenness"}
    for name, guide in GUIDE.items():
        assert guide.title and guide.what and guide.use and guide.read and guide.limit, name
    assert GUIDE["vari"].experimental and not GUIDE["gcc"].experimental
    assert MAIN[:2] == ("green_cover", "greenness")
    assert GUIDE["green_cover"].unit == "%"
