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
