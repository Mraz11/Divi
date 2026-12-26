# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A town on the Analyse screen: its Town and zones card and page, where zones are drawn."""

from pathlib import Path

import pytest
from nicegui.testing import User

from avispria.app.surface_workflow import run_analysis
from avispria.app.ui.state import STATE
from avispria.app.zones_workflow import drawn
from forestscene import area_file, scene
from uihelpers import set_text

pytestmark = [pytest.mark.anyio, pytest.mark.nicegui_main_file("tests/ui/ui_main.py")]


@pytest.fixture
def town(tmp_path: Path) -> Path:
    results, _ = scene(tmp_path)
    run_analysis(results, "urban")
    return results.parent


async def test_a_town_has_a_zones_page_where_zones_are_drawn(
    user: User, town: Path, tmp_path: Path
) -> None:
    STATE.maps_folder = str(town)
    await user.open("/analyse")
    await user.should_see("Town and zones", retries=100)
    await user.should_see("draw zones to compare them")
    with pytest.raises(AssertionError):
        user.find(marker="card-fields")  # a farm's page: not in a town
    user.find(marker="open-zones").click()
    await user.should_see("Tree canopy", retries=100)
    for tile in ("All green", "Sealed", "Buildings", "Places to plant", "hottest first"):
        await user.should_see(tile)
    user.find(marker="zones-editor")
    set_text(user, "zones-file-input", str(area_file(tmp_path, (0, 100), (0, 200), "kml")))
    user.find(marker="zones-add").click()
    await user.should_see("Zones: 1 drawn.", retries=100)
    assert len(drawn(town / "results")) == 1
    user.find(marker="zones-apply").click()
    await user.should_see("Zones at 30% canopy", retries=300)
    await user.should_see("0.5 ha, drawn")
