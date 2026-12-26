# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The catalogue of analyses the Analyse screen shows."""

from avispria.core.analyses import SWITCHES
from avispria.core.analysis_catalogue import (
    BY_KEY,
    CATALOGUE,
    GROUPS,
    STATES,
    concerns,
    headline,
    status,
)


def test_every_analysis_has_a_group_a_question_and_a_real_switch() -> None:
    switches = {s.key for s in SWITCHES}
    assert len(BY_KEY) == len(CATALOGUE)
    for a in CATALOGUE:
        assert a.group in GROUPS and a.what.endswith("?") and a.title
        assert a.switch is None or a.switch in switches
    assert {a.switch for a in CATALOGUE if a.switch} == switches  # every switch has a card
    always = [a.key for a in CATALOGUE if a.switch is None and a.profiles is None]
    assert always == ["ground", "trees"]
    assert [(a.key, a.profiles) for a in CATALOGUE if a.profiles] == [
        ("fields", ("farm",)),
        ("zones", ("urban",)),
        ("water", ("water",)),
    ]


def test_issue_codes_belong_to_the_analyses_they_concern() -> None:
    assert concerns(BY_KEY["landcover"], "LC001")
    assert concerns(BY_KEY["symptoms"], "CH003") and concerns(BY_KEY["symptoms"], "QA021")
    assert concerns(BY_KEY["ground"], "CH002") and not concerns(BY_KEY["ground"], "LC001")


def test_the_state_says_what_the_card_offers() -> None:
    lc = BY_KEY["landcover"]
    none: frozenset[str] = frozenset()
    assert status(lc, True, frozenset({"landcover"}), False, none) == "off"
    assert status(lc, False, none, False, none) == "not made"
    assert status(lc, True, none, True, frozenset({"LC001"})) == "out of date"
    assert status(lc, True, none, False, frozenset({"LC001"})) == "check"
    assert status(lc, True, none, False, frozenset({"QA021"})) == "ready"
    assert status(BY_KEY["ground"], True, frozenset({"ground"}), False, none) == "ready"
    assert set(STATES) == {"off", "not made", "out of date", "waiting", "check", "edited", "ready"}
    trees, cover = BY_KEY["trees"], BY_KEY["landcover"]
    assert status(trees, True, none, False, none, waiting=True) == "waiting"
    assert status(trees, True, none, False, none, edited=True) == "edited"
    codes = frozenset({cover.codes[0]})
    assert status(cover, True, none, False, codes) == "check"
    assert status(cover, True, none, False, codes, checked=True) == "ready"


def test_each_card_has_its_headline_number() -> None:
    surface = {
        "metrics": {
            "trees": 186,
            "tree_canopy_pct": 12.0,
            "green_pct": 19.0,
            "impervious_pct": 59.0,
            "confidence_mean": 45.0,
            "buildings": 81,
            "built_area_m2": 8197.0,
            "rooftop_green_m2": 349.0,
            "canopy_30_rule_met": False,
            "buildings_near_green_space_pct": None,
            "street_shade_pct": None,
        },
        "heat": {"made": True, "day": "2026-11-15"},
    }
    canopy = {"height_p95_m": 14.2, "ground_source": "engine", "ground_seen_pct": 40.0}
    inventory = {
        "biomass": {
            "agb_kg_jucker": {"median": 54700, "low": 42400, "high": 73600},
            "co2e_kg": {"median": 93700},
        },
        "symptoms": {"candidates": 112, "candidate_crown_area_pct": 63.0},
        "indices": {"indices": ["gcc", "exg"]},
    }

    def h(key: str) -> tuple[str, str]:
        return headline(key, surface, canopy, inventory)

    assert h("ground")[0] == "14.2 m" and "seen in 40%" in h("ground")[1]
    assert h("trees") == ("186", "trees; canopy 12% of the area")
    assert h("landcover")[0] == "19% green" and "confidence 45 of 100" in h("landcover")[1]
    assert h("buildings")[0] == "81" and "8,197 m2 of roof" in h("buildings")[1]
    assert h("biomass")[0] == "54.7 t" and "(42.4 to 73.6 t)" in h("biomass")[1]
    assert h("symptoms")[0] == "112" and h("indices")[0] == "2"
    assert h("rule_3_30_300")[0] == "30% not met" and "none of 0.5 ha" in h("rule_3_30_300")[1]
    assert h("heat")[0] == "made" and h("street_shade") == ("", "") and h("roads") == ("", "")
    assert headline("ground", {}, {}, {}) == ("", "")
