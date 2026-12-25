# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
import pytest
from nicegui import ui
from nicegui.testing import User

from avispria.app.ui.state import STATE
from avispria.app.ui.widgets import PathField
from uihelpers import set_text, value_of

pytestmark = [pytest.mark.anyio, pytest.mark.nicegui_main_file("tests/ui/ui_main.py")]


def _shown(user: User, marker: str) -> str:
    return str(next(iter(user.find(marker=f"{marker}-known").elements)).text)


async def test_a_folder_the_project_knows_is_one_line_with_a_change_button(user: User) -> None:
    seen: list[str] = []

    @ui.page("/known-folder-test")
    def page() -> None:
        field = PathField(
            "Maps folder", value="/data/maps", marker="k", remembered=True, hint="Where it is."
        )
        field.input.on_value_change(lambda: seen.append(field.value))
        PathField("Empty", value="", marker="e", remembered=True)
        PathField("Plain", value="/data/x", marker="p")

    await user.open("/known-folder-test")
    assert _shown(user, "k") == "/data/maps"
    await user.should_not_see("Where it is.")  # the hint comes with the box
    with pytest.raises(AssertionError):
        user.find(marker="k-input")
    user.find(marker="e-input")  # nothing known yet: the box, to fill in
    user.find(marker="p-input")  # not a project folder: always the box
    with pytest.raises(AssertionError):
        user.find(marker="e-change")
    user.find(marker="k-change").click()
    assert value_of(user, "k-input") == "/data/maps"
    await user.should_see("Where it is.")
    set_text(user, "k-input", '"/data/other"')
    assert seen[-1] == "/data/other" and value_of(user, "k-input") == "/data/other"


@pytest.mark.parametrize(
    ("path", "marker", "attr"),
    [
        ("/check", "photos", "photo_folder"),
        ("/process", "photos", "photo_folder"),
        ("/analyse", "analyse-folder", "maps_folder"),
        ("/export", "export-folder", "maps_folder"),
        ("/figure", "figure-folder", "maps_folder"),
    ],
)
async def test_each_screen_shows_the_folder_given_earlier_without_asking_again(
    user: User, tmp_path, path: str, marker: str, attr: str
) -> None:
    setattr(STATE, attr, str(tmp_path))
    await user.open(path)
    assert _shown(user, marker) == str(tmp_path)
    with pytest.raises(AssertionError):
        user.find(marker=f"{marker}-input")
