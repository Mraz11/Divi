# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Installing the map-making engine: the pinned file, checked, installed quietly."""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import pytest
import requests

from avispria.adapters import odm_install
from avispria.adapters.odm_install import (
    PINNED,
    InstallError,
    Pin,
    check_setup,
    download,
    install_windows,
    target,
    uninstall,
)

DATA = b"setup " * 5000


def pin_for(data: bytes) -> Pin:
    return Pin(
        "3.6.2",
        "https://example.invalid/ODM_Setup_3.6.2.exe",
        hashlib.sha256(data).hexdigest(),
        len(data),
    )


class Response:
    def __init__(self, data: bytes, fail: bool = False) -> None:
        self.data, self.fail = data, fail

    def __enter__(self) -> Response:
        return self

    def __exit__(self, *exc: object) -> None:
        pass

    def raise_for_status(self) -> None:
        if self.fail:
            raise requests.HTTPError("404 Not Found")

    def iter_content(self, size: int) -> list[bytes]:
        return [self.data[i : i + 7000] for i in range(0, len(self.data), 7000)]


def test_the_pinned_engine_is_the_signed_windows_setup() -> None:
    assert PINNED.url.endswith(f"/v{PINNED.version}/ODM_Setup_{PINNED.version}.exe")
    assert len(PINNED.sha256) == 64 and PINNED.size > 100_000_000
    assert target(Path("/home/me/Divi")).as_posix() == f"/home/me/Divi/engine/ODM-{PINNED.version}"


def test_a_download_is_checked_before_it_is_kept(tmp_path: Path) -> None:
    pin, seen = pin_for(DATA), []
    dest = tmp_path / "ODM_Setup.exe"
    got = download(pin, dest, lambda p, s: seen.append(p), get=lambda *a, **k: Response(DATA))
    assert got.read_bytes() == DATA and seen[-1] == 100.0
    again: list[float] = []
    download(pin, dest, lambda p, s: again.append(p), get=lambda *a, **k: Response(b""))
    assert again == [100.0]  # the complete earlier download is used
    other = tmp_path / "other.exe"
    with pytest.raises(InstallError, match="checksum differs"):
        download(pin, other, lambda p, s: None, get=lambda *a, **k: Response(b"tampered" * 9))
    assert not other.exists() and not (tmp_path / "other.part.exe").exists()
    with pytest.raises(InstallError, match="could not be downloaded"):
        download(pin, other, lambda p, s: None, get=lambda *a, **k: Response(DATA, fail=True))
    with pytest.raises(InstallError, match="stopped"):
        download(pin, other, lambda p, s: None, lambda: True, get=lambda *a, **k: Response(DATA))


def test_a_setup_chosen_by_hand_must_be_the_same_file(tmp_path: Path) -> None:
    setup = tmp_path / "setup.exe"
    setup.write_bytes(DATA)
    check_setup(setup, pin_for(DATA))
    with pytest.raises(InstallError, match="is not ODM"):
        check_setup(setup, PINNED)


def test_the_setup_runs_quietly_for_this_user_into_divis_folder(tmp_path: Path) -> None:
    dest = tmp_path / "Divi" / "engine" / "ODM-3.6.2"
    calls: list[list[str]] = []

    def setup(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        calls.append(args)
        dest.mkdir(parents=True)
        for name, text in (("run.py", ""), ("VERSION", "3.6.2\n"), ("run.bat", ""), ("run.sh", "")):
            (dest / name).write_text(text, encoding="utf-8")
        return subprocess.CompletedProcess(args, 0)

    found = install_windows(tmp_path / "ODM_Setup.exe", dest, run=setup)
    assert found.version == "3.6.2" and found.root == dest
    assert {"/VERYSILENT", "/SUPPRESSMSGBOXES", "/CURRENTUSER", f"/DIR={dest}"} <= set(calls[0])

    def refused(args: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(args, 5)

    with pytest.raises(InstallError, match="setup stopped"):
        install_windows(tmp_path / "ODM_Setup.exe", tmp_path / "engine" / "ODM-x", run=refused)


def test_only_divis_own_engine_is_removed(tmp_path: Path) -> None:
    mine = tmp_path / "engine" / "ODM-3.6.2"
    mine.mkdir(parents=True)
    uninstall(mine)
    assert not mine.exists()
    with pytest.raises(InstallError, match="left alone"):
        uninstall(tmp_path / "ODM")


def test_docker_needs_docker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(odm_install.shutil, "which", lambda name: None)
    with pytest.raises(InstallError, match="Docker is not installed"):
        odm_install.pull_docker()
