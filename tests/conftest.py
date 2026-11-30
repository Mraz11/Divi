# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
import sys
from pathlib import Path

import pytest

pytest_plugins = ["nicegui.testing.user_plugin"]

# make shared test helpers (tiffbuild) importable under importlib import mode
sys.path.insert(0, str(Path(__file__).resolve().parent))


@pytest.fixture(autouse=True)
def plain_cli_output(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make command-line output identical wherever the tests run.

    Typer forces colour whenever GITHUB_ACTIONS is set (GitHub's runners), and the colour
    codes split the text the tests look for (e.g. an option name inside an error box).
    Tests must not depend on the environment they run in, so colour is switched off.
    """
    from typer import rich_utils

    monkeypatch.setattr(rich_utils, "FORCE_TERMINAL", None)
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.setenv("NO_COLOR", "1")


@pytest.fixture
def anyio_backend() -> str:
    """Async tests (the simulated user of the window interface) run on asyncio."""
    return "asyncio"


@pytest.fixture(autouse=True)
def no_engine_on_this_computer(monkeypatch: pytest.MonkeyPatch) -> None:
    """An OpenDroneMap installed on the test computer must not change what the tests do:
    tests that need one give their own (tests/fakes/fake_odm.py)."""
    from avispria.app import process_engines

    monkeypatch.setattr(process_engines, "find_odm", lambda: None)


@pytest.fixture(autouse=True)
def engine_lock_of_its_own(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Each test holds the engine in its own folder, never the computer's (``~/Divi``)."""
    from avispria.app import process_engines

    monkeypatch.setattr(process_engines, "engine_lock_file", lambda: tmp_path / "engine.lock")
