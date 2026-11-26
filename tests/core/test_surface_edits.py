# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Buildings, roads, 3-30-300 and symptom checks corrected by hand."""

import numpy as np

from avispria.core.buildings import describe_buildings
from avispria.core.landcover import BUILDING, GRASS, PAVED, ROOF_GREEN, TALL_OTHER, LandCover
from avispria.core.roads import find_roads
from avispria.core.surface_edits import (
    BuildingStep,
    RoadStep,
    RuleInputs,
    SurfaceEdits,
    apply_buildings,
    green_spaces,
    homes,
)
from avispria.core.symptoms import agreement


def cover() -> LandCover:
    classes = np.full((40, 40), GRASS, dtype=np.uint8)
    buildings = np.zeros((40, 40), dtype=np.int32)
    buildings[2:6, 2:6], buildings[10:14, 10:14] = 1, 2
    classes[buildings > 0] = BUILDING
    return LandCover(classes, np.full((40, 40), 60, np.uint8), buildings, None)


def box(r0: int, r1: int, c0: int, c1: int) -> np.ndarray:
    m = np.zeros((40, 40), bool)
    m[r0:r1, c0:c1] = True
    return m


def test_buildings_drawn_removed_measured_and_greened() -> None:
    steps = [
        BuildingStep("remove", cell=(3, 3)),
        BuildingStep("draw", mask=box(20, 24, 20, 26)),
        BuildingStep("height", cell=(21, 21), height_m=12.0),
        BuildingStep("green", cell=(11, 11)),
        BuildingStep("not-green", cell=(30, 30)),  # no building there
    ]
    out = apply_buildings(cover(), steps)
    assert out.cover.classes[3, 3] == TALL_OTHER and out.cover.buildings[3, 3] == 0
    assert out.cover.buildings.max() == 2  # renumbered: the old 2, and the drawn one
    assert (out.cover.classes[10:14, 10:14] == ROOF_GREEN).all()
    drawn = int(out.cover.buildings[21, 21])
    assert out.heights == {drawn: 12.0}
    assert out.counts == {"drawn": 1, "removed": 1, "heights": 1, "roofs": 1, "not_found": 1}
    h = np.full((40, 40), 6.0)
    found = describe_buildings(out.cover, h, 0.5, np.ones((40, 40), bool), out.heights)
    by_id = {b.id: b for b in found}
    assert by_id[drawn].height_m == 12.0 and by_id[drawn].floors == 4 and by_id[drawn].height_set
    assert not by_id[3 - drawn].height_set
    ungreen = apply_buildings(out.cover, [BuildingStep("not-green", cell=(11, 11))])
    assert (ungreen.cover.classes[10:14, 10:14] == BUILDING).all()


def test_roads_drawn_and_removed() -> None:
    classes = np.full((60, 60), GRASS, dtype=np.uint8)
    classes[28:34, :] = PAVED  # a 3 m wide, 30 m long road at 0.5 m cells
    paved = LandCover(classes, np.full((60, 60), 60, np.uint8), np.zeros((60, 60), np.int32), None)
    auto = find_roads(paved, 0.5)
    assert len(auto.roads) == 1
    gone = find_roads(paved, 0.5, steps=[RoadStep("remove", cell=(30, 30))])
    assert gone.roads == [] and gone.paved_other_m2 > 0
    lane = np.zeros((60, 60), bool)
    lane[5:9, 5:15] = True  # short and wide: never a road by the rules
    drawn = find_roads(paved, 0.5, steps=[RoadStep("draw", mask=lane, width_m=2.0)])
    assert len(drawn.roads) == 2 and any(r.width_m == 2.0 for r in drawn.roads)
    assert find_roads(paved, 0.5, steps=[RoadStep("remove", cell=(99, 99))]).roads


def test_homes_and_green_spaces() -> None:
    buildings = cover().buildings
    rule = RuleInputs(not_homes=((3, 3),), homes=((30, 30), (99, 0)))
    assert homes(buildings, {1: (3, 3), 2: (11, 11)}, rule) == [(11, 11), (30, 30)]
    green = np.zeros((40, 40), bool)
    green[20:40, 20:40] = True  # 400 cells = 100 m2 at 0.5 m
    assert not green_spaces(green, 0.5, RuleInputs()).any()  # under 0.5 ha
    small = RuleInputs(min_green_m2=50.0)
    assert green_spaces(green, 0.5, small).sum() == 400
    cut = RuleInputs(min_green_m2=50.0, not_green=box(20, 40, 20, 35))
    assert not green_spaces(green, 0.5, cut).any()  # what is left is under 50 m2
    drawn = RuleInputs(green=box(0, 2, 0, 2))
    assert green_spaces(green, 0.5, drawn).sum() == 4
    assert not SurfaceEdits().any and SurfaceEdits(rule=small).any


def test_agreement_with_the_rules() -> None:
    flagged = {1: True, 2: True, 3: False, 4: False}
    said = {1: "symptoms", 2: "healthy", 3: "symptoms", 4: "unsure", 9: "healthy"}
    found = agreement(flagged, said)
    assert found["checked"] == 4 and found["unsure"] == 1
    assert found["candidates_checked"] == 2 and found["candidates_confirmed"] == 1
    assert found["missed"] == 1 and found["agreement_pct"] == 33.3
    assert agreement(flagged, {})["agreement_pct"] is None
