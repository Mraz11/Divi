# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Installing Dīvi's own map-making engine (ODM), the same way from the screen and the terminal.

Windows: download ODM's signed setup (about 245 MB, checked against its SHA-256), install it
quietly into ``~/Divi/engine``, then delete the setup. Linux: ``docker pull`` ODM's image. Mac:
ODM has no Mac version, so the message says to use WebODM or Docker.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from avispria.adapters import odm_install, odm_local
from avispria.adapters.odm_install import PINNED, InstallError
from avispria.adapters.odm_local import OdmInstall
from avispria.app import process_engines
from avispria.app.paths import app_home

SIZE_MB = round(PINNED.size / 1e6)
MAC = (
    "OpenDroneMap has no Mac version, so Dīvi cannot install its engine here. Use WebODM "
    "(https://webodm.org/download) or Docker, and Dīvi will use them"
)


@dataclass(frozen=True)
class Steps:
    """What installing calls; replaced in tests."""

    download: Callable[..., Path] = odm_install.download
    install_windows: Callable[..., OdmInstall] = odm_install.install_windows
    pull_docker: Callable[..., None] = odm_install.pull_docker
    find: Callable[[Path, str | None], OdmInstall | None] = odm_local.find_odm


def installed() -> OdmInstall | None:
    return process_engines.find_odm()


def install(
    progress: Callable[[float, str], None],
    should_cancel: Callable[[], bool] = lambda: False,
    setup: Path | None = None,
    platform: str = sys.platform,
    home: Path | None = None,
    steps: Steps | None = None,
) -> OdmInstall:
    """Install the engine (or find the one already there); raises InstallError with what to do."""
    home = app_home() if home is None else home
    steps = Steps() if steps is None else steps
    found = steps.find(home, PINNED.version)
    if found is not None:
        progress(100.0, f"{found.label} is already installed")
        return found
    if platform == "darwin":
        raise InstallError(MAC)
    if platform != "win32":
        progress(0.0, f"downloading ODM {PINNED.version} with Docker (about 3 GB, once)")
        steps.pull_docker(PINNED)
        found = steps.find(home, PINNED.version)
        if found is None:
            raise InstallError("Docker downloaded the engine but Dīvi cannot start it")
        progress(100.0, f"{found.label} is ready")
        return found
    dest = odm_install.target(home)
    if setup is not None:
        odm_install.check_setup(setup)
        file = setup
    else:
        file = steps.download(
            PINNED,
            home / "engine" / Path(PINNED.url).name,
            lambda p, text: progress(p * 0.8, f"downloading: {text}"),
            should_cancel,
        )
    progress(80.0, "installing (a few minutes; Windows may ask for permission once)")
    result = steps.install_windows(file, dest)
    if setup is None:
        file.unlink(missing_ok=True)  # 245 MB not needed any more
    progress(100.0, f"{result.label} is ready")
    return result


def remove(home: Path | None = None) -> Path:
    """Remove the engine Dīvi installed; returns its folder."""
    dest = odm_install.target(app_home() if home is None else home)
    odm_install.uninstall(dest)
    return dest
