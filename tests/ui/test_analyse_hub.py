# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Analyse screen's tool to compare with an earlier flight."""

from pathlib import Path

import pytest
from nicegui.testing import User

from avispria.app.ui.state import STATE
from changescene import two_flights
from uihelpers import set_text

pytestmark = [pytest.mark.anyio, pytest.mark.nicegui_main_file("tests/ui/ui_main.py")]


async def test_an_earlier_flight_is_compared_from_the_analyse_screen(
    user: User, tmp_path: Path
) -> None:
    root, earlier = two_flights(tmp_path)
    STATE.maps_folder = str(root.parent)
    await user.open("/analyse")
    await user.should_see("Compare with an earlier flight", retries=100)
    user.find(marker="change").click()
    set_text(user, "change-earlier-input", str(earlier))
    user.find(marker="change-run").click()
    await user.should_see("Raised:", retries=300)
    from avispria.app.figure import layers

    assert "height_change" in layers(root)  # offered on the maps from now on


async def test_the_maps_are_checked_against_checkpoints_from_the_analyse_screen(
    user: User, tmp_path: Path
) -> None:
    from avispria.app.surface_workflow import run_analysis
    from checkpointscene import checkpoints
    from forestscene import scene

    root, _ = scene(tmp_path)
    run_analysis(root, "forest")
    STATE.maps_folder = str(root.parent)
    await user.open("/analyse")
    await user.should_see("Check against points measured on the ground", retries=100)
    user.find(marker="accuracy").click()
    set_text(user, "accuracy-file-input", str(checkpoints(root, tmp_path)))
    user.find(marker="accuracy-run").click()
    await user.should_see("RMSEz", retries=300)
