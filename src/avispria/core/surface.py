# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dīvi's analysis engine: one pass from height and colour to land cover, objects and the
numbers a forester, a farmer or a town planner asks for.

    height above ground ─┬─ roughness ─┐
    colour (excess green, CIE Lab) ────┼─ land cover + confidence (landcover.py)
    shadow predicted from the 3D model ┘        │
       and the sun at photo time (shade.py)     ├─ crowns of trees (crowns.py)
                                                ├─ buildings, roofs, rooftop green (buildings.py)
                                                ├─ roads and street trees (roads.py)
                                                ├─ water bodies and bare land (outlines)
                                                └─ cover, green, 30/300 rules, street shade

Nothing here reads or writes files: ``app/surface_workflow.py`` does that.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy import ndimage as ndi

from avispria.core.buildings import Building, describe_buildings
from avispria.core.cover_parts import Piece, pieces
from avispria.core.crowns import CrownReport, analyse_crowns, local_spread
from avispria.core.landcover import (
    BUILDING,
    GRASS,
    LOW_OBJECT,
    PAVED,
    ROOF_GREEN,
    SHRUB,
    SOIL,
    TREE,
    WATER,
    LandCover,
    classify,
    paint,
)
from avispria.core.profiles import Profile
from avispria.core.roads import RoadReport, find_roads
from avispria.core.safety import Issue
from avispria.core.shade import shaded_share, shadow_mask
from avispria.core.surface_edits import (
    RuleInputs,
    SurfaceEdits,
    apply_buildings,
    green_spaces,
    homes,
)

FloatArray = NDArray[np.float64]
LOW_CONFIDENCE = 60
LOW_SUN_DEG = 25.0  # as in sun.py: below this colours and shadows mislead
OUTLINE_MIN_M2 = 25.0  # water and bare patches smaller than this get no outline


@dataclass(frozen=True)
class Outlines:
    """Pieces of one class, for their outlines: a label per cell and a record per piece."""

    labels: NDArray[np.int32]
    pieces: list[Piece]


@dataclass(frozen=True)
class SurfaceResult:
    cover: LandCover
    crowns: CrownReport
    buildings: list[Building]
    roads: RoadReport | None
    shadow: NDArray[np.bool_] | None  # predicted at photo time
    metrics: dict[str, Any]
    issues: list[Issue] = field(default_factory=list)
    water: Outlines | None = None  # water bodies
    bare: Outlines | None = None  # bare soil and sand
    automatic: NDArray[np.uint8] | None = None  # the classes before the hand corrections (if any)
    automatic_tops: CrownReport | None = None  # the crowns before buildings were corrected


def analyse_surface(
    height: FloatArray,
    cell_m: float,
    prof: Profile,
    *,
    dsm: FloatArray | None = None,
    rgb: FloatArray | None = None,
    sun: tuple[float, float] | None = None,
    shade_at: tuple[float, float] | None = None,
    ground_estimated: bool = False,
    tree_boxes: list[tuple[int, int, int, int]] | None = None,
    painted: Sequence[tuple[NDArray[np.bool_], int]] = (),  # areas painted by hand: mask, class
    edits: SurfaceEdits | None = None,  # buildings, roads and 3-30-300 corrected by hand
    water: NDArray[np.bool_] | None = None,  # open water found from the colours
) -> SurfaceResult:
    """``height`` above ground and optional ``dsm``/``rgb`` on one north-up grid of ``cell_m``.
    ``sun`` is (elevation, azimuth) at photo time; ``shade_at`` the sun to compute street shade
    for (for example 14:00 on a summer day)."""
    shadow = None
    if sun is not None and dsm is not None:
        shadow = shadow_mask(dsm, cell_m, *sun)
    low_sun = sun is not None and sun[0] < LOW_SUN_DEG
    cover = classify(
        height, cell_m, prof, rgb, shadow, ground_estimated, 0.7 if low_sun else 1.0, water
    )
    first = cover
    if painted:
        cover = paint(cover, painted)
    edits = edits or SurfaceEdits()
    by_hand = apply_buildings(cover, edits.buildings) if edits.buildings else None
    if by_hand is not None:
        cover = by_hand.cover
    h = np.nan_to_num(height)
    trees_only = np.where(cover.buildings > 0, 0.0, np.where(np.isnan(height), np.nan, h))
    crowns = analyse_crowns(trees_only, cell_m, rgb, None if sun is None else sun[0], tree_boxes)
    automatic_tops = None
    if not np.array_equal(cover.buildings > 0, first.buildings > 0):  # buildings corrected
        found = np.where(first.buildings > 0, 0.0, np.where(np.isnan(height), np.nan, h))
        automatic_tops = analyse_crowns(
            found, cell_m, rgb, None if sun is None else sun[0], tree_boxes
        )  # what the rules found, kept for scoring them (labels_score)
    smooth = local_spread(h, cell_m) < prof.flat_spread_m
    heights = None if by_hand is None else by_hand.heights
    buildings = describe_buildings(cover, height, cell_m, smooth, heights) if prof.buildings else []
    roads = find_roads(cover, cell_m, crowns.crowns, edits.roads) if prof.roads else None
    street_shade = None
    if shade_at is not None and roads is not None and roads.roads:
        tree_surface = np.where(cover.classes == TREE, h, 0.0)
        mask = shadow_mask(tree_surface, cell_m, *shade_at)
        street_shade = round(shaded_share(mask, roads.labels > 0) * 100, 1)
    metrics = _metrics(cover, crowns, buildings, roads, cell_m, street_shade, edits.rule)
    water_labels, water_bodies = pieces(cover.classes == WATER, cell_m, OUTLINE_MIN_M2)
    bare_labels, bare_patches = pieces(cover.classes == SOIL, cell_m, OUTLINE_MIN_M2)
    metrics |= {
        "water_bodies": len(water_bodies),
        "water_m2": round(sum(p.area_m2 for p in water_bodies), 1),
        "bare_patches": len(bare_patches),
        "bare_m2": round(sum(p.area_m2 for p in bare_patches), 1),
    }
    if by_hand is not None:
        metrics["building_edits"] = by_hand.counts
    issues: list[Issue] = []
    if metrics["confidence_mean"] < LOW_CONFIDENCE:
        issues.append(
            Issue(
                "warning",
                "LC001",
                f"the land cover is uncertain over much of the map (mean confidence "
                f"{metrics['confidence_mean']:.0f} of 100): shadows, an estimated ground or "
                "heights close to the class limits; check it against the orthophoto",
            )
        )
    issues.extend(crowns.issues)
    return SurfaceResult(
        cover,
        crowns,
        buildings,
        roads,
        shadow,
        metrics,
        issues,
        Outlines(water_labels, water_bodies),
        Outlines(bare_labels, bare_patches),
        None if cover is first else first.classes,
        automatic_tops,
    )


def _metrics(
    cover: LandCover,
    crowns: CrownReport,
    buildings: list[Building],
    roads: RoadReport | None,
    cell_m: float,
    street_shade: float | None,
    rule: RuleInputs,
) -> dict[str, Any]:
    cls = cover.classes
    valid = cls != 0
    n = max(1, int(np.count_nonzero(valid)))

    def pct(*codes: int) -> float:
        return round(float(np.isin(cls, codes).sum()) / n * 100.0, 1)

    roof_area = sum(b.area_m2 for b in buildings)
    roof_green = sum(b.green_m2 for b in buildings)
    canopy = pct(TREE)
    out: dict[str, Any] = {
        "area_m2": round(n * cell_m * cell_m, 1),
        "cover_pct": cover.shares(),
        "tree_canopy_pct": canopy,
        "green_pct": pct(GRASS, SHRUB, TREE, ROOF_GREEN),
        "impervious_pct": pct(PAVED, BUILDING, LOW_OBJECT),
        "trees": crowns.trees,
        "dieback_candidates": crowns.dieback_candidates,
        "buildings": len(buildings),
        "built_area_m2": round(roof_area, 1),
        "building_height_median_m": (
            round(float(np.median([b.height_m for b in buildings])), 1) if buildings else None
        ),
        "rooftop_green_m2": round(roof_green, 1),
        "rooftop_green_pct_of_roofs": round(roof_green / roof_area * 100, 1) if roof_area else 0.0,
        "canopy_30_rule_met": canopy >= rule.canopy_target_pct,
        "canopy_target_pct": rule.canopy_target_pct,
        "green_space_reach_m": rule.reach_m,
        "green_space_min_m2": rule.min_green_m2,
        "buildings_near_green_space_pct": _near_green(cover, buildings, cell_m, rule),
        "street_shade_pct": street_shade,
        "confidence_mean": round(float(cover.confidence[valid].mean()), 1) if valid.any() else 0.0,
    }
    if roads is not None:
        length = sum(r.length_m for r in roads.roads)
        street = sum(r.street_trees for r in roads.roads)
        out |= {
            "roads": len(roads.roads),
            "road_length_m": round(length, 1),
            "paved_not_road_m2": roads.paved_other_m2,
            "street_trees": street,
            "street_trees_per_100m": round(street / length * 100, 1) if length else 0.0,
            "street_tree_gaps": sum(r.gaps for r in roads.roads),
        }
    return out


def _near_green(
    cover: LandCover, buildings: list[Building], cell_m: float, rule: RuleInputs
) -> float | None:
    """Share of homes within ``rule.reach_m`` (300 m) of a green space (the '300' of the
    3-30-300 rule): every building is a home unless marked otherwise, homes can be added; green
    spaces are those of at least ``rule.min_green_m2`` (0.5 ha) plus those drawn by hand. None
    when there is no home or no green space. A map smaller than 300 m can only show what lies
    inside it."""
    centres = {b.id: (round(b.row), round(b.col)) for b in buildings}
    places = homes(cover.buildings, centres, rule)
    if not places:
        return None
    big = green_spaces(np.isin(cover.classes, (GRASS, SHRUB, TREE)), cell_m, rule)
    if not big.any():
        return None
    reach = ndi.distance_transform_edt(~big) * cell_m
    near = [reach[r, c] <= rule.reach_m for r, c in places]
    return round(float(sum(near)) / len(near) * 100, 1)
