# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The colour index maps say what they are and how to read them."""

from pathlib import Path

import pytest
from nicegui.testing import User

from avispria.app.figure import layers
from avispria.app.surface_workflow import run_analysis
from avispria.app.ui.state import STATE
from forestscene import scene

pytestmark = [pytest.mark.anyio, pytest.mark.nicegui_main_file("tests/ui/ui_main.py")]


async def test_the_index_page_has_meaningful_maps_and_a_guide(user: User, tmp_path: Path) -> None:
    results, _ = scene(tmp_path)
    run_analysis(results, "forest")
    found = layers(results)
    keys = [k for k in found if k.startswith("index:")]
    assert keys[:2] == ["index:green_cover", "index:greenness"]  # the meaningful ones first
    assert found["index:green_cover"].unit == "%"
    assert found["index:greenness"].low_text == "palest plants"
    assert "experimental" in found["index:vari"].title
    STATE.maps_folder = str(results.parent)
    await user.open("/analyse/indices")
    await user.should_see("How to use these maps", retries=100)
    await user.should_see("not measured by a special camera")
    user.find(marker="guide-green_cover")
    user.find(marker="guide-experimental")
    await user.should_see("Green cover (% of the ground within 5 m)")
