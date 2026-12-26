# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One survey, analysed for any of the four kinds of place at once."""

import pytest

from avispria.core.profiles import KINDS, PROFILES, kinds_of, profile


def test_one_kind_is_its_own_profile() -> None:
    for name in KINDS:
        assert profile(name) == PROFILES[name]


def test_several_kinds_make_one_profile_that_does_what_each_does() -> None:
    both = profile("farm+water")
    assert both.name == "farm+water" and kinds_of(both.name) == ("farm", "water")
    assert both.fields and both.water and not both.zones
    assert both.low_m == 0.3 and both.ground_window_m == 80.0
    assert both.grey_is_soil  # a farm without a town: grey fields are soil
    assert both.not_here == ("street_shade", "rule_3_30_300")  # neither wants them
    assert profile("water,farm") == both  # any order, commas too
    town_farm = profile("farm+urban")
    assert town_farm.zones and town_farm.fields and town_farm.roads
    assert not town_farm.grey_is_soil  # a town's grey is paving
    assert town_farm.not_here == ()  # the town wants its measures
    everything = profile("forest+farm+urban+water")
    assert everything.name == "forest+farm+urban+water"
    assert "and" in everything.title


def test_unknown_kinds_and_none_are_refused() -> None:
    with pytest.raises(ValueError, match="unknown"):
        profile("desert")
    with pytest.raises(ValueError, match="unknown"):
        profile("")
