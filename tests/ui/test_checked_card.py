# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
from pathlib import Path

import pytest
from nicegui.testing import User

from avispria.app.checked_areas import checked_file
from avispria.app.ui.state import STATE
from forestscene import area_file, scene
from uihelpers import set_text

pytestmark = [pytest.mark.anyio, pytest.mark.nicegui_main_file("tests/ui/ui_main.py")]


@pytest.fixture
def maps(tmp_path: Path) -> Path:
    results, _ = scene(tmp_path)
    return results.parent


async def test_the_blocks_are_given_on_analyse_and_shown_on_the_maps(
    user: User, maps: Path, tmp_path: Path
) -> None:
    STATE.maps_folder = str(maps)
    await user.open("/analyse")
    await user.should_see("Areas you check in full", retries=100)
    await user.should_see("No blocks kept yet")
    with pytest.raises(AssertionError):
        user.find(marker="outline-checked")  # nothing to show yet
    set_text(user, "checked-file-input", str(tmp_path / "missing.kml"))
    user.find(marker="checked-keep").click()
    await user.should_see("is not there", retries=100)
    block = area_file(tmp_path, (0, 110), (0, 110), "kml")
    set_text(user, "checked-file-input", str(block))
    user.find(marker="checked-keep").click()
    await user.should_see("1 block kept with these maps.", retries=200)
    assert checked_file(maps / "results") is not None
    box = next(iter(user.find(marker="outline-checked").elements))
    assert box.value is True  # shown from the start: it is where you check
    await user.open("/analyse/trees")  # the tree editor: where most of the checking is
    await user.should_see("Checked areas", retries=100)
    await user.open("/analyse")
    await user.should_see("1 block kept with these maps.", retries=200)
    user.find(marker="checked-forget").click()
    await user.should_see("No blocks kept yet", retries=200)
    assert checked_file(maps / "results") is None
