# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A farm on the Analyse screen: its own Fields card and page, where the fields are drawn."""

from pathlib import Path

import pytest
from nicegui.testing import User

from avispria.app.fields_workflow import drawn
from avispria.app.surface_workflow import run_analysis
from avispria.app.ui.pages.drawn_editors import field_at
from avispria.app.ui.state import STATE
from forestscene import area_file, scene
from uihelpers import set_text

pytestmark = [pytest.mark.anyio, pytest.mark.nicegui_main_file("tests/ui/ui_main.py")]


@pytest.fixture
def farm(tmp_path: Path) -> Path:
    results, _ = scene(tmp_path)
    run_analysis(results, "farm")
    return results.parent


async def test_a_farm_has_a_fields_page_where_the_fields_are_given(
    user: User, farm: Path, tmp_path: Path
) -> None:
    STATE.maps_folder = str(farm)
    await user.open("/analyse")
    await user.should_see("Fields and crops", retries=100)
    await user.should_see("draw your fields to see each one")
    with pytest.raises(AssertionError):
        user.find(marker="card-roads")  # a town measure: not on a farm's screen
    user.find(marker="open-fields").click()
    await user.should_see("Green crop", retries=100)
    for tile in ("Bare or ploughed", "Water", "Crop height", "Trees in the fields"):
        await user.should_see(tile)
    user.find(marker="fields-editor")
    set_text(user, "fields-file-input", str(area_file(tmp_path, (0, 60), (0, 200), "kml")))
    user.find(marker="fields-add").click()
    await user.should_see("Fields: 1 drawn.", retries=100)
    assert len(drawn(farm / "results")) == 1
    user.find(marker="fields-apply").click()
    await user.should_see("Field states", retries=300)
    await user.should_see("0.3 ha, drawn")
    await user.should_see("Weak patches")
    await user.should_see("places to walk to")


def test_a_click_inside_a_field_finds_it() -> None:
    square = [[90.0, 23.0], [90.001, 23.0], [90.001, 23.001], [90.0, 23.001]]
    steps = [{"kind": "draw", "ring": square}, {"kind": "draw", "ring": square}]
    assert field_at(steps, 90.0005, 23.0005) == 1  # the last drawn, on top
    assert field_at(steps, 91.0, 23.0) is None


async def test_a_bare_soil_surface_is_given_on_the_fields_page(
    user: User, farm: Path, tmp_path: Path
) -> None:
    from avispria.app.reference_surface import reference_file

    STATE.maps_folder = str(farm)
    await user.open("/analyse/fields")
    await user.should_see("Bare soil for the crop height", retries=100)
    await user.should_see("Crop height from")
    user.find(marker="bare-soil").click()
    set_text(user, "bare-soil-file-input", str(farm / "results" / "odm_dem" / "dsm.tif"))
    user.find(marker="bare-soil-keep").click()
    await user.should_see("Bare-soil surface kept", retries=300)
    assert reference_file(farm / "results") is not None
