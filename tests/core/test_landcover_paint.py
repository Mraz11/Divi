# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Land cover painted by hand: certain cells, buildings made, joined and taken away."""

import numpy as np
import pytest

from avispria.core.landcover import BUILDING, GRASS, NO_DATA, ROOF_GREEN, TREE, LandCover, paint


def cover() -> LandCover:
    classes = np.full((10, 10), GRASS, dtype=np.uint8)
    classes[0, :] = NO_DATA
    buildings = np.zeros((10, 10), dtype=np.int32)
    buildings[2:4, 2:4] = 1
    buildings[6:8, 6:8] = 2
    classes[buildings > 0] = BUILDING
    return LandCover(classes, np.full((10, 10), 60, np.uint8), buildings, None)


def box(r0: int, r1: int, c0: int, c1: int) -> np.ndarray:
    m = np.zeros((10, 10), bool)
    m[r0:r1, c0:c1] = True
    return m


def test_painting_sets_class_and_certainty_but_not_no_data() -> None:
    out = paint(cover(), [(box(0, 2, 0, 2), TREE)])
    assert out.classes[1, 1] == TREE and out.confidence[1, 1] == 100
    assert out.classes[0, 0] == NO_DATA and out.confidence[0, 0] == 60


def test_buildings_are_taken_away_joined_and_made() -> None:
    out = paint(cover(), [(box(2, 4, 2, 4), TREE)])  # the first building was a tree
    assert out.buildings.max() == 1 and out.buildings[7, 7] == 1  # numbered again from 1
    joined = paint(cover(), [(box(3, 6, 3, 5), BUILDING)])  # an extension of building 1
    assert joined.buildings[5, 4] == joined.buildings[2, 2] == 1
    made = paint(cover(), [(box(8, 10, 0, 3), BUILDING)])
    assert made.buildings[9, 1] == 3
    green = paint(cover(), [(box(6, 8, 6, 8), ROOF_GREEN)])  # still building 2, now green
    assert green.buildings[7, 7] == 2 and green.classes[7, 7] == ROOF_GREEN


def test_later_areas_paint_over_earlier_and_unknown_classes_are_refused() -> None:
    out = paint(cover(), [(box(4, 6, 0, 10), TREE), (box(5, 6, 0, 10), GRASS)])
    assert out.classes[4, 0] == TREE and out.classes[5, 0] == GRASS
    with pytest.raises(ValueError, match="cannot be painted"):
        paint(cover(), [(box(1, 2, 1, 2), NO_DATA)])
