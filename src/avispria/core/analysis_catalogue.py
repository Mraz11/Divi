# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Every analysis Dīvi offers after the maps are made, grouped as the Analyse screen shows them.

For each: what it answers, the switch that turns it off (None: always made, everything stands
on it), the map layers and outlines that show it, the issue codes that concern it, and its
headline number, worked out from the summaries the analysis writes. The state of each
(not made, off, needs a check, ready, out of date) comes from ``status``. Nothing here reads
files: ``app/analysis_status.py`` does.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

GROUPS = ("Farm", "Town", "Water", "Foundations", "Cover", "Climate", "Carbon", "Plant health")


@dataclass(frozen=True)
class Analysis:
    key: str
    title: str
    group: str
    what: str  # the question it answers, in one sentence
    switch: str | None  # the key in core.analyses that turns it off; None = always made
    layers: tuple[str, ...] = ()  # raster layers (app.figure.LAYERS keys, "index:*" for all)
    vectors: tuple[str, ...] = ()  # outlines: crowns, buildings, roads, water, bare_land
    codes: tuple[str, ...] = ()  # issue codes that concern it
    profiles: tuple[str, ...] | None = None  # the site profiles it is made for; None: all


CATALOGUE: tuple[Analysis, ...] = (
    Analysis(
        "fields",
        "Fields and crops",
        "Farm",
        "How much of the farm is green crop, crop in flower, bare or ploughed, or under water, "
        "and what does each field hold?",
        None,
        ("landcover", "orthophoto"),
        ("fields", "weak_patches"),
        (),
        ("farm",),
    ),
    Analysis(
        "zones",
        "Town and zones",
        "Town",
        "How much of the town is tree canopy, green or sealed, and how does each zone (a ward, "
        "a block) compare?",
        None,
        ("landcover", "orthophoto"),
        ("zones", "places_to_plant"),
        (),
        ("urban",),
    ),
    Analysis(
        "water",
        "Rivers and water bodies",
        "Water",
        "Where is the water, how wide are the rivers, how much is covered by floating plants, "
        "where are the chars, and how planted or built-up are the banks?",
        None,
        ("landcover", "orthophoto"),
        ("water_bodies", "river_widths"),
        (),
        ("water",),
    ),
    Analysis(
        "ground",
        "Ground and canopy height",
        "Foundations",
        "How high is everything above the ground, and how sure is the ground under it?",
        None,
        ("chm", "dtm", "ground_sigma", "dsm"),
        (),
        ("CH001", "CH002", "CH005", "CH006", "RQ001", "RQ002", "RQ003", "RQ004", "DOMING"),
    ),
    Analysis(
        "trees",
        "Trees and crowns",
        "Foundations",
        "Where is each tree, how tall, and how wide is its crown?",
        None,
        ("chm",),
        ("crowns",),
        (),
    ),
    Analysis(
        "landcover",
        "Land cover",
        "Cover",
        "How much is tree canopy, shrubs, grass, water, bare soil, paving and roof?",
        "landcover",
        ("landcover", "confidence"),
        ("water", "bare_land", "roads"),
        ("LC001",),
    ),
    Analysis(
        "buildings",
        "Buildings and green roofs",
        "Cover",
        "Where are the buildings, how tall, and how much of their roofs is green?",
        "buildings",
        ("landcover",),
        ("buildings",),
        (),
    ),
    Analysis(
        "roads",
        "Roads and street trees",
        "Cover",
        "How many trees line the streets, and where are the gaps in the rows?",
        "roads",
        ("landcover",),
        ("roads", "crowns"),
        (),
    ),
    Analysis(
        "street_shade",
        "Street shade",
        "Climate",
        "How much of the streets do trees shade in the hottest hour?",
        "street_shade",
        ("landcover",),
        ("roads", "crowns"),
        (),
    ),
    Analysis(
        "heat",
        "Sun and brightness (not temperature)",
        "Climate",
        "Which surfaces get the most sun by day and are darkest, so likely to heat most (a "
        "relative rank; an RGB camera cannot measure temperature)?",
        "heat",
        ("heat_index", "sun_hours", "sky_view"),
        (),
        (),
    ),
    Analysis(
        "rule_3_30_300",
        "3-30-300 rule",
        "Climate",
        "Is there 30% canopy, and is every building within 300 m of a green space?",
        "rule_3_30_300",
        ("landcover",),
        ("buildings",),
        (),
    ),
    Analysis(
        "biomass",
        "Biomass and CO2",
        "Carbon",
        "How much wood and carbon do the trees hold, with its uncertainty?",
        "biomass",
        ("chm",),
        ("crowns",),
        (),
    ),
    Analysis(
        "indices",
        "Green cover and colour indices",
        "Plant health",
        "How much of the ground is green plants, and where are plants paler than the rest of "
        "this flight (from the photo's colours, not measured bands)?",
        "indices",
        ("index:*",),
        (),
        ("QA021",),
    ),
    Analysis(
        "symptoms",
        "Visible symptoms",
        "Plant health",
        "Which crowns look discoloured or thin, to check on the ground?",
        "symptoms",
        ("orthophoto",),
        ("crowns",),
        ("CH003", "QA021"),
    ),
)

BY_KEY = {a.key: a for a in CATALOGUE}


def concerns(analysis: Analysis, code: str) -> bool:
    return any(code == c or (len(c) < 5 and code.startswith(c)) for c in analysis.codes)


def _num(value: Any, digits: int = 0) -> str:
    return f"{float(value):,.{digits}f}" if isinstance(value, int | float) else "-"


def _farm_line(fields: Mapping[str, Any], farm: Mapping[str, Any]) -> tuple[str, str]:
    """The Fields card: the fields drawn, or the whole farm until some are."""
    if fields.get("fields"):
        states = fields.get("states") or {"-": 0}
        most = max(states.items(), key=lambda kv: kv[1])[0]
        return (
            f"{_num(fields['fields'])} fields",
            f"{_num(fields.get('fields_ha'), 1)} ha; mostly {most}",
        )
    crops = (farm.get("green_pct") or 0) + (farm.get("flowering_pct") or 0)
    return (
        f"{_num(crops)}% crops",
        f"bare or ploughed {_num(farm.get('bare_pct'))}%; draw your fields to see each one",
    )


def _town_line(zones: Mapping[str, Any], town: Mapping[str, Any]) -> tuple[str, str]:
    """The Town card: the whole map, and the zones once drawn."""
    sealed = f"sealed {_num(town.get('sealed_pct'))}%, green {_num(town.get('green_pct'))}%"
    if zones.get("zones"):
        return f"{_num(town.get('canopy_pct'))}% tree canopy", (
            f"{sealed}; {_num(zones['zones'])} zones, {_num(zones.get('meeting_30'))} with 30% "
            "canopy"
        )
    return f"{_num(town.get('canopy_pct'))}% tree canopy", f"{sealed}; draw zones to compare them"


def headline(
    key: str,
    surface: Mapping[str, Any],
    canopy: Mapping[str, Any],
    inventory: Mapping[str, Any],
) -> tuple[str, str]:
    """(the number, what it is) for the card of an analysis; ("", "") when not made.

    ``surface``, ``canopy`` and ``inventory`` are the summaries the analysis writes."""
    metrics = surface.get("metrics") or {}
    biomass = inventory.get("biomass") or {}
    agb = biomass.get("agb_kg_jucker") or {}
    co2 = biomass.get("co2e_kg") or {}
    symptoms = inventory.get("symptoms") or {}
    indices = (inventory.get("indices") or {}).get("indices") or []
    cover = (inventory.get("indices") or {}).get("green_cover") or {}
    heat = surface.get("heat") or {}
    fields = surface.get("fields") or {}
    farm = fields.get("farm") or {}
    zones = surface.get("zones") or {}
    waters = surface.get("water_bodies") or {}
    town = zones.get("town") or {}
    found: dict[str, tuple[bool, str, str]] = {
        "fields": (bool(farm), *_farm_line(fields, farm)),
        "zones": (bool(town), *_town_line(zones, town)),
        "water": (
            "bodies" in waters,
            f"{_num(waters.get('bodies'))} water bod{'y' if waters.get('bodies') == 1 else 'ies'}",
            f"{_num(waters.get('water_ha'), 2)} ha of water; floating plants "
            f"{_num(waters.get('floating_pct'))}%; chars {_num(waters.get('char_ha'), 2)} ha",
        ),
        "ground": (
            "height_p95_m" in canopy,
            f"{_num(canopy.get('height_p95_m'), 1)} m",
            f"95th percentile height; ground {canopy.get('ground_source', '-')}, seen in "
            f"{_num(canopy.get('ground_seen_pct'))}% of the area",
        ),
        "trees": (
            "trees" in metrics,
            _num((inventory.get("trees") or {}).get("count", metrics.get("trees"))),
            f"trees; canopy {_num(metrics.get('tree_canopy_pct'))}% of the area",
        ),
        "landcover": (
            "green_pct" in metrics,
            f"{_num(metrics.get('green_pct'))}% green",
            f"sealed {_num(metrics.get('impervious_pct'))}%; confidence "
            f"{_num(metrics.get('confidence_mean'))} of 100",
        ),
        "buildings": (
            "built_area_m2" in metrics,
            _num(metrics.get("buildings")),
            f"buildings, {_num(metrics.get('built_area_m2'))} m2 of roof, "
            f"{_num(metrics.get('rooftop_green_m2'))} m2 green",
        ),
        "roads": (
            "road_length_m" in metrics,
            f"{_num(metrics.get('street_trees_per_100m'), 1)} per 100 m",
            f"street trees along {_num(metrics.get('road_length_m'))} m of road; "
            f"{_num(metrics.get('street_tree_gaps'))} gap(s)",
        ),
        "street_shade": (
            metrics.get("street_shade_pct") is not None,
            f"{_num(metrics.get('street_shade_pct'))}%",
            "of the roads shaded by trees at 14:00",
        ),
        "heat": (
            bool(heat.get("made")),
            "made" if heat.get("made") else "",
            f"relative ranks for {heat.get('day', 'the flight day')}; not temperature",
        ),
        "rule_3_30_300": (
            "canopy_30_rule_met" in metrics,
            "30% met" if metrics.get("canopy_30_rule_met") else "30% not met",
            f"canopy {_num(metrics.get('tree_canopy_pct'))}%; buildings near green space: "
            + (
                f"{_num(metrics.get('buildings_near_green_space_pct'))}%"
                if metrics.get("buildings_near_green_space_pct") is not None
                else "none of 0.5 ha in the map"
            ),
        ),
        "biomass": (
            bool(agb),
            f"{_num((agb.get('median') or 0) / 1000, 1)} t",
            f"indicative above-ground biomass ({_num((agb.get('low') or 0) / 1000, 1)} to "
            f"{_num((agb.get('high') or 0) / 1000, 1)} t); CO2 "
            f"{_num((co2.get('median') or 0) / 1000, 1)} t; not a carbon inventory",
        ),
        "indices": (
            bool(indices),
            f"{_num(cover.get('mean_pct'))}% green" if cover else _num(len(indices)),
            "green cover of the ground; greenness and index maps, with how to read them"
            if cover
            else "colour index maps, relative to this flight",
        ),
        "symptoms": (
            "candidates" in symptoms,
            _num(symptoms.get("candidates")),
            f"crowns to check on the ground ({_num(symptoms.get('candidate_crown_area_pct'))}% "
            "of the crown area)",
        ),
    }
    made, number, label = found.get(key, (False, "", ""))
    return (number, label) if made else ("", "")


STATES = {
    "off": "Switched off",
    "not made": "Not made yet",
    "out of date": "Out of date",
    "waiting": "Edits not applied yet",
    "check": "Needs a check",
    "edited": "Edited by hand",
    "ready": "Ready",
}
TREE_EDITS = frozenset({"trees", "biomass", "symptoms"})  # what tree corrections change


def status(
    analysis: Analysis,
    made: bool,
    switched_off: frozenset[str],
    out_of_date: bool,
    codes: frozenset[str],
    *,
    waiting: bool = False,  # corrections saved after it was made
    edited: bool = False,  # made with corrections
    checked: bool = False,  # a person marked it as checked
) -> str:
    """One of STATES: what the card shows and what its button does."""
    if analysis.switch is not None and analysis.switch in switched_off:
        return "off"
    if not made:
        return "not made"
    if out_of_date:
        return "out of date"
    if waiting:
        return "waiting"
    if not checked and any(concerns(analysis, c) for c in codes):
        return "check"
    return "edited" if edited else "ready"
