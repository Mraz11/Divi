# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Finding and calling OpenDroneMap on this computer."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from avispria.adapters import odm_local
from avispria.adapters.odm_local import OdmInstall, arguments, command, find_odm, native


def _odm(root: Path, version: str = "3.6.2") -> Path:
    root.mkdir(parents=True)
    (root / "run.py").write_text("", encoding="utf-8")
    (root / "VERSION").write_text(f"{version}\n", encoding="utf-8")
    (root / ("run.bat" if os.name == "nt" else "run.sh")).write_text("", encoding="utf-8")
    return root


def test_options_become_odm_arguments() -> None:
    args = arguments({"dsm": True, "pc-quality": "medium", "skip-3dmodel": False, "x": None})
    assert args == ["--dsm", "--pc-quality", "medium"]


def test_the_command_for_an_installed_odm_and_for_docker(tmp_path: Path) -> None:
    installed = native(_odm(tmp_path / "ODM"))
    assert installed is not None and installed.version == "3.6.2"
    cmd = command(installed, tmp_path / "maps", "results", {"dsm": True})
    assert (
        cmd[-4:] == ["--project-path", str((tmp_path / "maps").resolve()), "results", "--dsm"][-4:]
    )
    assert "ODM 3.6.2 in" in installed.label
    image = OdmInstall("docker", "3.6.2", None, ("docker", "run", "--rm", "-i"))
    cmd = command(image, tmp_path / "maps", "results", {"dtm": True})
    assert f"{(tmp_path / 'maps').resolve()}:/datasets" in cmd
    assert cmd[cmd.index("--project-path") + 1] == "/datasets" and "opendronemap/odm:3.6.2" in cmd
    assert "(Docker image)" in image.label


def test_divis_own_engine_is_found_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DIVI_ODM", raising=False)
    home = tmp_path / "Divi"
    assert native(tmp_path) is None  # not an ODM folder
    _odm(home / "engine" / "ODM-3.5.5", "3.5.5")
    _odm(home / "engine" / "ODM-3.6.2", "3.6.2")
    found = find_odm(home)
    assert found is not None and found.version == "3.6.2"
    monkeypatch.setenv("DIVI_ODM", str(_odm(tmp_path / "elsewhere", "9.9.9")))
    found = find_odm(home)
    assert found is not None and found.version == "9.9.9"


def test_photos_are_linked_or_copied_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    photos = []
    for i in range(3):
        photo = tmp_path / "flight" / f"DJI_{i}.JPG"
        photo.parent.mkdir(exist_ok=True)
        photo.write_bytes(b"x" * (10 + i))
        photos.append(photo)
    said: list[str] = []
    images = tmp_path / "maps" / "results" / "images"
    odm_local.place_photos(photos, images, said.append)
    assert sorted(p.name for p in images.iterdir()) == ["DJI_0.JPG", "DJI_1.JPG", "DJI_2.JPG"]
    assert said == ["3 photos given to the engine (0 copied, 3 linked)"]
    odm_local.place_photos(photos, images, said.append)  # already there: nothing to do
    assert len(said) == 1

    def no_links(src: object, dst: object) -> None:
        raise OSError("another drive")

    monkeypatch.setattr(odm_local.os, "link", no_links)
    other = tmp_path / "other" / "images"
    odm_local.place_photos(photos, other, said.append)
    assert said[-1] == "3 photos given to the engine (3 copied, 0 linked)"
    assert (other / "DJI_2.JPG").read_bytes() == b"x" * 12


def test_a_finished_run_keeps_only_what_dvi_uses(tmp_path: Path) -> None:
    project = tmp_path / "results"
    for folder in ("images", "opensfm", "odm_meshing", "odm_orthophoto", "odm_dem"):
        (project / folder).mkdir(parents=True)
    odm_local.tidy(project)
    assert sorted(p.name for p in project.iterdir()) == ["odm_dem", "odm_orthophoto"]
