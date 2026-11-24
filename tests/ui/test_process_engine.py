# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Make maps says which engine it uses, and installs Dīvi's own with one button."""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path

import pytest
from nicegui.testing import User

from avispria.adapters.odm_install import InstallError
from avispria.adapters.odm_local import OdmInstall
from avispria.app import engine_setup, process_engines
from avispria.app.ui.pages import process_engine

pytestmark = [pytest.mark.anyio, pytest.mark.nicegui_main_file("tests/ui/ui_main.py")]
READY = OdmInstall("native", "3.6.2", Path("/home/me/Divi/engine/ODM-3.6.2"), ("run.bat",))


async def test_an_installed_engine_is_named(user: User, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(process_engines, "find_odm", lambda: READY)
    await user.open("/process")
    await user.should_see("Engine: ODM 3.6.2", retries=50)
    await user.should_see("WebODM is not needed")
    await user.should_not_see("Install the engine")


async def test_one_button_installs_the_engine(user: User, monkeypatch: pytest.MonkeyPatch) -> None:
    gate, found = threading.Event(), {"odm": None}

    def install(progress: Callable[[float, str], None], cancel: object) -> OdmInstall:
        progress(40.0, "downloading: 98 of 245 MB")
        gate.wait(10)
        found["odm"] = READY  # type: ignore[assignment]
        return READY

    monkeypatch.setattr(process_engines, "find_odm", lambda: found["odm"])
    monkeypatch.setattr(engine_setup, "install", install)
    await user.open("/process")
    await user.should_see("not installed yet", retries=50)
    user.find(marker="install-engine").click()
    await user.should_see("98 of 245 MB", retries=50)
    await user.open("/process")  # the page opened again meanwhile: the install is still shown
    await user.should_see("Installing Dīvi's engine", retries=50)
    gate.set()
    await user.should_see("Engine: ODM 3.6.2", retries=100)
    assert process_engine.installing() is None


async def test_a_failed_install_says_what_to_do(
    user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    def install(progress: object, cancel: object) -> OdmInstall:
        raise InstallError("the engine could not be downloaded (offline). Check the internet")

    monkeypatch.setattr(engine_setup, "install", install)
    await user.open("/process")
    await user.should_see("not installed yet", retries=50)
    user.find(marker="install-engine").click()
    await user.should_see("Check the internet", retries=100)
    await user.should_see("Install the engine")  # and it can be tried again


async def test_on_a_mac_the_panel_explains_webodm(user: User) -> None:
    from nicegui import ui

    @ui.page("/engine-on-mac")
    def page() -> None:
        process_engine.EngineSection(platform="darwin")

    await user.open("/engine-on-mac")
    await user.should_see("no Mac version", retries=50)
