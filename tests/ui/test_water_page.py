# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A river survey on the Analyse screen: its Rivers and water bodies card and page."""

from pathlib import Path

import pytest
from nicegui.testing import User

from avispria.app.surface_workflow import run_analysis
from avispria.app.ui.state import STATE
from forestscene import scene

pytestmark = [pytest.mark.anyio, pytest.mark.nicegui_main_file("tests/ui/ui_main.py")]


async def test_a_river_survey_has_a_water_page(user: User, tmp_path: Path) -> None:
    results, _ = scene(tmp_path)
    run_analysis(results, "water")
    STATE.maps_folder = str(results.parent)
    await user.open("/analyse")
    await user.should_see("Rivers and water bodies", retries=100)
    with pytest.raises(AssertionError):
        user.find(marker="card-street_shade")
    user.find(marker="open-water").click()
    for tile in ("Water bodies", "Open water", "Floating plants", "Chars", "Narrows", "Banks"):
        await user.should_see(tile, retries=100)
    await user.should_see("no depth")
