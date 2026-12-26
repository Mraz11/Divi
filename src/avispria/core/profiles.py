# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What was mapped: forest, farm or town. One engine, three sets of thresholds, and on a farm
no town measures (roads, street shade, the 3-30-300 checks).

Every analysis in Dīvi starts from the same layers (height above ground, surface roughness,
colour, predicted shadow); a profile only says where the class boundaries lie and which objects
are worth extracting. Values are documented next to each field so they can be argued with.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ProfileName = Literal["forest", "farm", "urban", "water"]


@dataclass(frozen=True)
class Profile:
    name: str  # one kind (ProfileName), or several joined by "+" (``combine``)
    title: str
    ground_window_m: float  # wider than the widest object with no ground in it
    low_m: float  # below: ground level (grass, crops, paving, soil, water)
    raised_m: float  # at or above: trees and buildings; between: shrubs, cars, walls
    green_threshold: float  # excess green (2g-r-b)/(r+g+b) above this is green vegetation
    flat_spread_m: float  # height spread within 1.5 m below this is a smooth (built) surface
    building_min_m2: float  # smaller smooth raised patches are not buildings
    roads: bool  # extract roads and street trees
    buildings: bool  # extract buildings and rooftop greenery
    grey_is_soil: bool = False  # grey ground away from buildings is bare soil, not paving
    not_here: tuple[str, ...] = ()  # analyses (core/analyses.py) that mean nothing here
    fields: bool = False  # outline the fields one by one (core/fields.py)
    zones: bool = False  # read the town zone by zone (core/zones.py)
    water: bool = False  # rivers, canals, ponds one by one (core/waterbodies.py)


PROFILES: dict[ProfileName, Profile] = {
    "forest": Profile(
        name="forest",
        title="Forest or plantation",
        ground_window_m=80.0,  # the widest closed stand without a gap
        low_m=0.5,
        raised_m=2.0,  # trees from 2 m, the canopy cover convention used by canopy.py
        green_threshold=0.02,
        flat_spread_m=0.15,
        building_min_m2=10.0,
        roads=True,  # forest roads and tracks, and the roads along the forest
        buildings=True,  # forest stations, sheds: found so they are not counted as trees
    ),
    "farm": Profile(
        name="farm",
        title="Farm, crops or orchard",
        ground_window_m=40.0,  # fields are open: a narrower window follows the terrain closely
        low_m=0.3,  # crops of a few decimetres are already above ground level
        raised_m=2.0,
        green_threshold=0.02,
        flat_spread_m=0.15,
        building_min_m2=10.0,
        roads=False,  # field ridges look like tracks; farm roads are not measured
        buildings=True,
        # ploughed, harvested and fallow fields are grey alluvial soil as often as brown: on a
        # farm only the yards around buildings are taken as paved (landcover.YARD_M)
        grey_is_soil=True,
        not_here=("roads", "street_shade", "rule_3_30_300"),  # town measures
        fields=True,
    ),
    "urban": Profile(
        name="urban",
        title="Town or city",
        ground_window_m=100.0,  # wider than the largest building block
        low_m=0.5,
        raised_m=2.5,  # walls and parked vans stay below
        green_threshold=0.02,
        flat_spread_m=0.15,
        building_min_m2=12.0,  # a small room or kiosk
        roads=True,
        buildings=True,
        zones=True,
    ),
    "water": Profile(
        name="water",
        title="River, canal or pond",
        ground_window_m=80.0,  # banks, chars and embankments are open ground
        low_m=0.3,  # floating plants, grass on the banks and low chars stay ground level
        raised_m=2.0,
        green_threshold=0.02,
        flat_spread_m=0.15,
        building_min_m2=10.0,
        roads=True,  # embankment roads and ghat lanes
        buildings=True,  # houses close to the water
        not_here=("street_shade", "rule_3_30_300"),
        water=True,
    ),
}


KINDS: tuple[ProfileName, ...] = ("forest", "farm", "urban", "water")
SHORT = {"forest": "Forest", "farm": "Farm", "urban": "Town", "water": "Water"}


def kinds_of(name: str) -> tuple[ProfileName, ...]:
    """The kinds in a profile's name ("farm+water", or "water,farm"), in KINDS order."""
    parts = {p.strip() for p in name.replace(",", "+").split("+") if p.strip()}
    unknown = parts - set(KINDS)
    if unknown or not parts:
        raise ValueError(
            f"unknown kind of place {', '.join(sorted(unknown)) or name!r}: choose any of "
            f"{', '.join(KINDS)}"
        )
    return tuple(k for k in KINDS if k in parts)


def combine(kinds: tuple[ProfileName, ...]) -> Profile:
    """One profile that does what each kind does: the analyses any of them wants, limits that
    keep the finest detail any needs (the lowest heights, the widest ground window)."""
    if len(kinds) == 1:
        return PROFILES[kinds[0]]
    each = [PROFILES[k] for k in kinds]
    wanted_by_all = set.intersection(*(set(p.not_here) for p in each))
    return Profile(
        name="+".join(kinds),
        title=", ".join(SHORT[k] for k in kinds[:-1]) + f" and {SHORT[kinds[-1]].lower()}",
        ground_window_m=max(p.ground_window_m for p in each),
        low_m=min(p.low_m for p in each),
        raised_m=min(p.raised_m for p in each),
        green_threshold=min(p.green_threshold for p in each),
        flat_spread_m=min(p.flat_spread_m for p in each),
        building_min_m2=min(p.building_min_m2 for p in each),
        roads=any(p.roads for p in each),
        buildings=any(p.buildings for p in each),
        grey_is_soil="farm" in kinds and "urban" not in kinds,  # a town's grey is paving
        not_here=tuple(a for a in each[0].not_here if a in wanted_by_all),
        fields=any(p.fields for p in each),
        zones=any(p.zones for p in each),
        water=any(p.water for p in each),
    )


def profile(name: str) -> Profile:
    """The profile of one kind of place, or of several ("farm+water")."""
    return combine(kinds_of(name))


def known(name: str) -> bool:
    """Is ``name`` one kind of place, or several joined by "+"?"""
    try:
        kinds_of(name)
    except ValueError:
        return False
    return True
