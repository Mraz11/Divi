# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fields one by one: what each holds."""

from __future__ import annotations

import numpy as np

from avispria.core import fields as F
from avispria.core import landcover as lc

CELL = 0.5  # the analysis grid (m)


def test_what_each_field_holds() -> None:
    labels = np.zeros((120, 120), np.int32)
    labels[:60, :60], labels[:60, 60:], labels[60:, :60], labels[60:, 60:] = 1, 2, 3, 4
    classes = np.full((120, 120), lc.SOIL, np.uint8)
    classes[:60, 60:] = lc.GRASS
    classes[60:, :60] = lc.GRASS
    classes[60:, 60:] = lc.WATER
    rgb = np.zeros((120, 120, 3))
    rgb[:] = (115, 110, 104)
    rgb[:60, 60:] = (78, 118, 52)
    rgb[60:, :60] = (205, 190, 60)  # yellow: in flower
    height = np.zeros((120, 120))
    height[:60, 60:] = 0.6
    found = {f.id: f for f in F.field_stats(labels, classes, rgb, height, CELL)}
    assert found[1].area_m2 == 900.0 and found[1].state == "bare or ploughed"
    assert found[1].bare_pct == 100.0 and found[1].trees_pct == 0.0
    assert found[2].state == "green crop" and found[2].green_pct == 100.0
    assert found[2].crop_height_m == 0.6
    assert found[3].state == "crop in flower" and found[3].flowering_pct == 100.0
    assert found[4].state == "flooded"
    mixed = np.where(np.indices((120, 120))[1] % 2 == 0, lc.SOIL, lc.GRASS).astype(np.uint8)
    green = rgb * 0 + (78, 118, 52)
    (half,) = F.field_stats(np.ones((120, 120), np.int32), mixed, green, height, CELL)
    assert half.state == "mixed" and half.green_pct == 50.0


def test_a_tall_crop_is_a_crop_and_trees_in_a_field_are_counted() -> None:
    labels = np.ones((40, 40), np.int32)
    classes = np.full((40, 40), lc.SHRUB, np.uint8)  # jute or maize over 0.3 m
    classes[:10] = lc.TREE
    rgb = np.zeros((40, 40, 3))
    rgb[:] = (60, 110, 40)
    (field,) = F.field_stats(labels, classes, rgb, np.full((40, 40), 1.8), CELL)
    assert field.state == "green crop" and field.green_pct == 75.0 and field.trees_pct == 25.0
    assert field.crop_height_m == 1.8


def test_the_whole_farm_and_the_top_of_the_crop() -> None:
    classes = np.full((10, 10), lc.GRASS, np.uint8)
    classes[:, 5:] = lc.SOIL
    rgb = np.zeros((10, 10, 3))
    rgb[...] = (60, 140, 50)  # green
    height = np.zeros((10, 10))
    height[:, :5] = np.linspace(0.2, 1.0, 5)  # a crop 0.2 to 1.0 m tall
    whole = F.whole_farm(classes, rgb, height, 1.0)
    assert whole is not None
    assert whole.green_pct == 50.0 and whole.bare_pct == 50.0
    assert whole.crop_height_m == 0.6 and whole.crop_top_m == 1.0  # its tallest tenth
    assert F.whole_farm(np.zeros((3, 3), np.uint8), rgb[:3, :3], height[:3, :3], 1.0) is None
