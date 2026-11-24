# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Installing Dīvi's engine: Windows downloads and installs, Linux pulls, Mac explains."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from typer.testing import CliRunner

from avispria.adapters.odm_install import PINNED, InstallError
from avispria.adapters.odm_local import OdmInstall
from avispria.app import engine_setup
from avispria.app.cli import app
from avispria.app.engine_setup import Steps, install, remove

READY = OdmInstall("native", PINNED.version, Path("/x/engine/ODM-3.6.2"), ("run.bat",))


class Calls:
    def __init__(self) -> None:
        self.done: list[str] = []
        self.ready: OdmInstall | None = None

    def steps(self) -> Steps:
        def download(pin: object, dest: Path, progress: object, cancel: object) -> Path:
            self.done.append("download")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b"setup")
            progress(50.0, "120 of 245 MB")  # type: ignore[operator]
            return dest

        def install_windows(setup: Path, dest: Path) -> OdmInstall:
            self.done.append(f"install {setup.name} -> {dest.name}")
            return READY

        def pull(pin: object) -> None:
            self.done.append("pull")
            self.ready = OdmInstall("docker", PINNED.version, None, ("docker",))

        return Steps(download, install_windows, pull, lambda home, version: self.ready)


def test_windows_downloads_installs_and_deletes_the_setup(tmp_path: Path) -> None:
    calls, seen = Calls(), []
    found = install(
        lambda p, t: seen.append((p, t)), platform="win32", home=tmp_path, steps=calls.steps()
    )
    assert found == READY
    assert calls.done == ["download", f"install ODM_Setup_{PINNED.version}.exe -> ODM-3.6.2"]
    assert not (tmp_path / "engine" / f"ODM_Setup_{PINNED.version}.exe").exists()
    assert seen[0] == (40.0, "downloading: 120 of 245 MB")  # the download is 80 % of the bar
    assert seen[-1][0] == 100.0 and "is ready" in seen[-1][1]


def test_a_setup_chosen_by_hand_is_checked_and_kept(tmp_path: Path) -> None:
    setup = tmp_path / "mine.exe"
    setup.write_bytes(b"not odm")
    with pytest.raises(InstallError, match="checksum differs"):
        install(
            lambda p, t: None, setup=setup, platform="win32", home=tmp_path, steps=Calls().steps()
        )
    assert setup.is_file()


def test_an_engine_already_there_is_not_installed_again(tmp_path: Path) -> None:
    calls = Calls()
    calls.ready = READY
    assert install(lambda p, t: None, platform="win32", home=tmp_path, steps=calls.steps()) == READY
    assert calls.done == []


def test_linux_pulls_the_docker_image_and_mac_explains(tmp_path: Path) -> None:
    calls = Calls()
    found = install(lambda p, t: None, platform="linux", home=tmp_path, steps=calls.steps())
    assert found.kind == "docker" and calls.done == ["pull"]
    with pytest.raises(InstallError, match="no Mac version"):
        install(lambda p, t: None, platform="darwin", home=tmp_path, steps=Calls().steps())


def test_a_pull_that_leaves_no_engine_says_so(tmp_path: Path) -> None:
    steps = Steps(pull_docker=lambda pin: None, find=lambda home, version: None)
    with pytest.raises(InstallError, match="cannot start it"):
        install(lambda p, t: None, platform="linux", home=tmp_path, steps=steps)


def test_remove_only_touches_divis_own_engine(tmp_path: Path) -> None:
    folder = tmp_path / "engine" / f"ODM-{PINNED.version}"
    folder.mkdir(parents=True)
    (folder / "run.py").write_text("", encoding="utf-8")
    assert remove(tmp_path) == folder and not folder.exists()


def test_the_command_installs_and_reports(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake(progress: object, setup: Path | None = None) -> OdmInstall:
        for p in (0.0, 5.0, 40.0, 41.0, 100.0):
            progress(p, f"at {p:g}")  # type: ignore[operator]
        return READY

    monkeypatch.setattr(engine_setup, "install", fake)
    result = CliRunner().invoke(app, ["install-engine"])
    assert result.exit_code == 0, result.output
    assert "at 40" in result.output and "at 41" not in result.output  # one line per 10 %
    assert "Ready: ODM 3.6.2" in result.output


def test_the_command_explains_a_failure(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def fail(progress: object, setup: Path | None = None) -> OdmInstall:
        raise InstallError("the engine could not be downloaded (offline)")

    monkeypatch.setattr(engine_setup, "install", fail)
    result = CliRunner().invoke(app, ["install-engine"])
    assert result.exit_code == 1 and "Not installed: the engine could not" in result.output
    monkeypatch.setattr(engine_setup, "remove", lambda: tmp_path / "engine" / "ODM-3.6.2")
    assert "Removed" in CliRunner().invoke(app, ["install-engine", "--remove"]).output


def test_the_engine_command_reports_divis_own_engine(monkeypatch: pytest.MonkeyPatch) -> None:
    from avispria.adapters import odm_local
    from avispria.app import process_engines

    monkeypatch.setattr(process_engines, "find_odm", lambda: READY)
    monkeypatch.setattr(odm_local, "supported_options", lambda odm: frozenset({"dsm", "dtm"}))
    result = CliRunner().invoke(app, ["engine"])
    assert result.exit_code == 0
    assert "ODM 3.6.2" in result.output and "WebODM is not needed" in result.output


def test_size_is_what_the_screen_says() -> None:
    assert engine_setup.SIZE_MB == 245
    assert hashlib.sha256(b"").hexdigest() != PINNED.sha256
