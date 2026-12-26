# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What to analyse is chosen after the flight, on the first page after it, any kinds at once."""

import pytest
from nicegui.testing import User

from avispria.app.ui.pages.kinds_picker import chosen
from avispria.app.ui.state import STATE

pytestmark = [pytest.mark.anyio, pytest.mark.nicegui_main_file("tests/ui/ui_main.py")]


async def test_the_kinds_are_ticked_on_check_my_photos_and_remembered(user: User) -> None:
    await user.open("/check")
    await user.should_see("What do you want to analyse?")
    assert chosen() == "forest"
    user.find(marker="kind-farm").click()
    user.find(marker="kind-water").click()
    assert STATE.analyse_kinds == ["forest", "farm", "water"]
    user.find(marker="kind-forest").click()
    assert chosen() == "farm+water"
    user.find(marker="kind-farm").click()
    user.find(marker="kind-water").click()  # the last one: kept
    assert chosen() in ("forest", "water")
    await user.should_see("Choose at least one kind of place.")
    await user.open("/process")
    await user.should_see("Then analysed for:")
