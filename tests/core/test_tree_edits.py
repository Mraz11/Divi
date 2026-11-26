# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Hand corrections to trees: replayed by place, never by number."""

import numpy as np
import pytest

from avispria.core.biomass import BiomassInputs, stand_biomass
from avispria.core.ground_edits import REACH_M, apply_marks
from avispria.core.tree_edits import ADDED_IDS, Step, Tree, apply_steps, measure_at, nearest

AUTO = [Tree(1, 0.0, 0.0, 10.0, 6.0, crown_id=1), Tree(2, 20.0, 0.0, 15.0, 8.0, crown_id=2)]


def flat(x: float, y: float) -> tuple[float, float]:
    return 12.0, 5.0


def test_steps_find_their_tree_by_place() -> None:
    steps = [
        Step("remove", 0.5, -0.5),
        Step("set", 21.0, 1.0, values={"height_m": 18, "dbh_cm": 40, "species": " Neem "}),
        Step("add", 40.0, 0.0),
        Step("move", 40.2, 0.1, to_x=42.0, to_y=1.0),
        Step("remove", 100.0, 100.0),  # nothing there: counted, not guessed
    ]
    out = apply_steps(AUTO, steps, flat)
    assert [t.id for t in out.trees] == [2, ADDED_IDS]
    edited, added = out.trees
    assert edited.source == "edited" and edited.height_m == 18 and edited.height_measured
    assert edited.dbh_cm == 40 and edited.species == "Neem" and edited.crown_id == 2
    assert added.source == "added" and (added.x, added.y) == (42.0, 1.0) and added.height_m == 12
    assert out.record() == {"added": 1, "removed": 1, "moved": 1, "changed": 1, "not_found": 1}
    assert out.edits == 4


def test_a_field_row_sets_a_tree_or_adds_one() -> None:
    out = apply_steps(
        AUTO, [Step("field", 0.0, 1.0, values={"dbh_cm": 30}), Step("field", 60, 0)], flat
    )
    assert out.trees[0].dbh_cm == 30 and out.trees[-1].source == "added"
    assert out.changed == 1 and out.added == 1


def test_a_moved_tree_keeps_a_measured_height_and_clearing_a_value_undoes_it() -> None:
    steps = [
        Step("set", 0, 0, values={"height_m": 9.5, "diameter_m": 4}),
        Step("move", 0, 0, to_x=1, to_y=1),
    ]
    tree = apply_steps(AUTO, steps, flat).trees[0]
    assert (tree.height_m, tree.diameter_m) == (9.5, 4)
    cleared = apply_steps(
        [tree], [Step("set", 1, 1, values={"height_m": "", "dbh_cm": None})], flat
    )
    assert not cleared.trees[0].height_measured and cleared.trees[0].dbh_cm is None
    with pytest.raises(ValueError, match="positive"):
        apply_steps(AUTO, [Step("set", 0, 0, values={"height_m": -2})], flat)


def test_nearest_reaches_within_the_crown() -> None:
    assert nearest(AUTO, 2.9, 0) == 0  # 2.9 m from the top, inside a 6 m crown
    assert nearest(AUTO, 0, 2.9, reach_m=1) == 0 and nearest(AUTO, 0, 3.5, reach_m=4) == 0
    assert nearest(AUTO, 10, 10) is None


def test_height_and_crown_are_measured_from_the_canopy() -> None:
    yy, xx = np.mgrid[0:60, 0:60]
    chm = np.clip(20 - np.hypot(yy - 30, xx - 30) * 0.5 * 2, 0, None)  # a cone, 20 m high
    height, diameter = measure_at(chm, 31.0, 29.0, cell_m=0.5)
    assert height == 20.0
    assert 9 < diameter < 11  # falls to half its height 10 cells (5 m) out
    assert measure_at(np.zeros((5, 5)), 2, 2, 0.5) == (0.0, 0.0)


def test_a_measured_stem_is_used_for_the_biomass() -> None:
    inputs = BiomassInputs(draws=300)
    h, cd, sd = np.array([15.0, 15.0]), np.array([8.0, 8.0]), np.array([0.5, 0.5])
    stand = stand_biomass(h, cd, sd, inputs, np.array([np.nan, 50.0]), np.array([False, True]))
    auto, measured = stand.trees
    assert (auto.route, measured.route) == ("jucker", "chave-dbh")
    assert measured.jucker_kg == measured.chave_kg != auto.jucker_kg


def test_ground_marks_lift_fade_and_rebuild() -> None:
    dsm = np.full((200, 200), 10.0)
    dsm[90:110, 90:110] = 14.0  # a flat roof the ground model took for ground
    ground = dsm.copy()
    ground[:, :] = np.where(dsm > 10, 14.0, 9.0)  # and 1 m too low everywhere else
    seen = np.ones(dsm.shape, bool)
    roof = np.zeros(dsm.shape, bool)
    roof[88:112, 88:112] = True
    out, seen_out, marks = apply_marks(dsm, ground, seen, 0.5, [(20, 20)], roof, areas=1)
    assert out[20, 20] == pytest.approx(10.0)  # lifted to the surface where marked
    far = 20 + int(REACH_M / 0.5) + 5
    assert out[far, far] == pytest.approx(9.0)  # and not beyond its reach
    assert out[100, 100] < 10.0  # the roof is no longer ground
    assert not seen_out[100, 100] and seen_out[20, 20]
    assert (out <= dsm + 1e-9).all()
    assert marks.points == 1 and marks.areas == 1 and marks.area_m2 == pytest.approx(144.0)
    same, _, nothing = apply_marks(dsm, ground, seen, 0.5, [(-5, 3)], None)
    assert np.array_equal(same, np.minimum(ground, dsm)) and nothing.points == 0
