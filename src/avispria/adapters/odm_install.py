# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Installing the map-making engine (OpenDroneMap) for Dīvi, so WebODM is not needed.

Dīvi installs one ODM version it has been tested with (``PINNED``), never "the latest": the
signed Windows setup from ODM's GitHub release, checked against its SHA-256 before it runs,
installed quietly for this user only (no administrator rights; ODM's setup allows that) into
Dīvi's own folder (``~/Divi/engine/ODM-<version>``). If Windows lacks the Visual C++ runtime,
ODM's setup installs it, and Windows may ask for permission once.

On Linux the same version is ODM's official Docker image (``docker pull``). ODM has no Mac
version: there, use WebODM or Docker.

ODM is free software under the AGPL, like Dīvi: https://github.com/OpenDroneMap/ODM
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import requests

from avispria.adapters.odm_local import DOCKER_IMAGE, OdmInstall, native
from avispria.adapters.safe_write import part_of

CHUNK = 1024 * 1024


@dataclass(frozen=True)
class Pin:
    version: str
    url: str
    sha256: str
    size: int  # bytes


PINNED = Pin(
    version="3.6.2",
    url="https://github.com/OpenDroneMap/ODM/releases/download/v3.6.2/ODM_Setup_3.6.2.exe",
    sha256="c9dbfabf0d066529a7b6c753fd45bf3366a0314266160cd677373bab4caff294",
    size=244_864_104,
)


class InstallError(RuntimeError):
    """The engine was not installed; the message says why and what to do."""


def target(home: Path, pin: Pin = PINNED) -> Path:
    return home / "engine" / f"ODM-{pin.version}"


def download(
    pin: Pin,
    dest: Path,
    progress: Callable[[float, str], None],
    should_cancel: Callable[[], bool] = lambda: False,
    get: Callable[..., requests.Response] = requests.get,
) -> Path:
    """The setup file, downloaded and checked; a complete earlier download is reused."""
    if dest.is_file() and dest.stat().st_size == pin.size and _sha256(dest) == pin.sha256:
        progress(100.0, "already downloaded")
        return dest
    part = part_of(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    digest, done = hashlib.sha256(), 0
    try:
        with get(pin.url, stream=True, timeout=60) as response:
            response.raise_for_status()
            with part.open("wb") as out:
                for chunk in response.iter_content(CHUNK):
                    if should_cancel():
                        raise InstallError("the download was stopped")
                    out.write(chunk)
                    digest.update(chunk)
                    done += len(chunk)
                    progress(
                        min(99.0, 100 * done / pin.size),
                        f"{done / 1e6:.0f} of {pin.size / 1e6:.0f} MB",
                    )
    except requests.RequestException as exc:
        part.unlink(missing_ok=True)
        raise InstallError(
            f"the engine could not be downloaded ({exc}). Check the internet connection and try "
            f"again, or download it yourself from {pin.url} and choose the file"
        ) from None
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    if digest.hexdigest() != pin.sha256:
        part.unlink(missing_ok=True)
        raise InstallError(
            "the downloaded engine is not the file Dīvi expects (its checksum differs): it was "
            "not installed. Try again; if it happens again, tell the Dīvi developers"
        )
    os.replace(part, dest)
    progress(100.0, "downloaded and checked")
    return dest


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_setup(path: Path, pin: Pin = PINNED) -> None:
    """A setup file chosen by hand must be the same file Dīvi would download."""
    if _sha256(path) != pin.sha256:
        raise InstallError(
            f"{path.name} is not ODM {pin.version}'s setup (its checksum differs). Download "
            f"{pin.url} and choose that file"
        )


def install_windows(
    setup: Path,
    dest: Path,
    run: Callable[..., subprocess.CompletedProcess[bytes]] = subprocess.run,
) -> OdmInstall:
    """Run ODM's setup quietly, for this user only, into ``dest``."""
    log = dest.parent / f"{dest.name}-setup.log"
    dest.parent.mkdir(parents=True, exist_ok=True)
    args = [
        str(setup),
        "/VERYSILENT",
        "/SUPPRESSMSGBOXES",
        "/NORESTART",
        "/CURRENTUSER",
        f"/DIR={dest}",
        f"/LOG={log}",
    ]
    try:
        done = run(args, check=False, timeout=3600)
    except (OSError, subprocess.SubprocessError) as exc:
        raise InstallError(f"the engine's setup could not run ({exc})") from None
    found = native(dest)
    if done.returncode != 0 or found is None:
        raise InstallError(
            f"the engine's setup stopped (code {done.returncode}); its log is {log}. Windows "
            "may have blocked it: run the setup yourself once and choose the folder "
            f"{dest}, then press Check again"
        )
    return found


def pull_docker(
    pin: Pin = PINNED, run: Callable[..., subprocess.CompletedProcess[bytes]] = subprocess.run
) -> None:
    """Linux: download ODM's official image of the pinned version."""
    exe = shutil.which("docker")
    if exe is None:
        raise InstallError(
            "Docker is not installed. Install Docker (https://docs.docker.com/engine/install/) "
            "and try again, or use WebODM"
        )
    done = run([exe, "pull", f"{DOCKER_IMAGE}:{pin.version}"], check=False, timeout=7200)
    if done.returncode != 0:
        raise InstallError(f"docker pull {DOCKER_IMAGE}:{pin.version} did not finish")


def uninstall(dest: Path) -> None:
    """Remove the engine Dīvi installed (only from Dīvi's own folder)."""
    if dest.parent.name != "engine" or not dest.name.startswith("ODM-"):
        raise InstallError(f"{dest} is not an engine Dīvi installed: it was left alone")
    shutil.rmtree(dest, ignore_errors=True)
