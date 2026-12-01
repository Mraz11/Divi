# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which map-making engine a job uses, and running it when it is Dīvi's own.

Two kinds of engine make the same maps:

* **ODM on this computer** (``odm_local``): OpenDroneMap run directly, installed by Dīvi (or
  by hand), or its Docker image. No WebODM, no server, no token. The photos go to
  ``<maps folder>/results/images`` and ODM writes the maps next to them, where Dīvi reads them.
* **WebODM** (its engine, NodeODX/NodeODM): the photos are sent to it and the results
  downloaded, as before.

``auto`` uses ODM on this computer when it is there, else WebODM.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import psutil

from avispria.adapters import engine_lock, odm_local, overviews, proc_tree
from avispria.adapters.engine import EngineInfo, TaskOutcome, connect, describe
from avispria.adapters.odm_install import PINNED
from avispria.adapters.odm_local import OdmInstall
from avispria.app.canopy_workflow import CANOPY_DIR
from avispria.app.paths import app_home
from avispria.app.surface_workflow import ANALYSIS_DIR

EngineChoice = Literal["auto", "odm", "webodm"]
RESULTS = "results"
LOCK_FILE = "engine.lock"


class NoEngine(RuntimeError):
    """No engine to make maps with; the message says how to get one."""


@dataclass(frozen=True)
class Engine:
    info: EngineInfo
    odm: OdmInstall | None = None  # ODM run directly
    node: object | None = None  # WebODM's engine

    @property
    def local(self) -> bool:
        return self.odm is not None


def find_odm() -> OdmInstall | None:
    return odm_local.find_odm(app_home(), PINNED.version)


def odm_info(odm: OdmInstall) -> EngineInfo:
    memory = psutil.virtual_memory()
    return EngineInfo(
        engine="ODM (on this computer)",
        engine_version=odm.version,
        api_version="",
        cpu_cores=os.cpu_count(),
        total_memory_gb=memory.total / 1024**3,
        available_memory_gb=memory.available / 1024**3,
        queue=0,
        max_images=None,
        options=odm_local.supported_options(odm),
    )


NO_ENGINE = (
    "no map-making engine was found. Install Dīvi's engine on the Make maps screen (Install "
    "the engine), or in a terminal: divi install-engine. Or start WebODM if you use it, or "
    "give the engine address under Advanced"
)


def choose(
    choice: EngineChoice,
    url: str | None,
    token: str | None,
    info: Callable[[str], None],
    find_node: Callable[[], object],
    find_local: Callable[[], OdmInstall | None] = find_odm,
) -> Engine:
    """The engine for this job (an address given by hand always means WebODM)."""
    if url is None and choice in ("auto", "odm"):
        odm = find_local()
        if odm is not None:
            info(f"using {odm.label}: no WebODM needed")
            return Engine(odm_info(odm), odm=odm)
        if choice == "odm":
            raise NoEngine(NO_ENGINE)
    if url is None:
        local = find_node()
        if local is None:
            raise NoEngine(NO_ENGINE)
        url, token = local.url, token or local.token  # type: ignore[attr-defined]
        if local.pid:  # type: ignore[attr-defined]
            info(f"using WebODM's local engine at {url} (token read from the running engine)")
        else:
            info(f"using the processing node at {url}")
    node = connect(url, token)
    return Engine(describe(node), node=node)


def engine_lock_file() -> Path:
    """The lock that keeps map-making to one job at a time on this computer."""
    return app_home() / LOCK_FILE


def run_local(
    odm: OdmInstall,
    out_dir: Path,
    photos: Sequence[Path],
    options: dict[str, object],
    progress: Callable[[float, str], None],
    info: Callable[[str], None],
    should_cancel: Callable[[], bool] | None,
) -> TaskOutcome:
    """Make the maps with ODM in ``out_dir/results``; a run there before continues (what it must
    make again is in ``options``: app/process_local.py). While another job makes maps on this
    computer, this one waits for it (adapters/engine_lock.py)."""

    def waiting(other: engine_lock.Holder) -> None:
        info(
            f"another map-making job is running on this computer ({other.describe()}): this one "
            "waits until it is done, as two at once take twice as long each and can run out of "
            "memory"
        )
        progress(0.0, "waiting for the other map-making job to finish")

    with engine_lock.one_at_a_time(engine_lock_file(), out_dir, waiting, should_cancel) as free:
        if not free:
            return TaskOutcome("", False, "CANCELED", "stopped while waiting", 0.0, [])
        return _run_local(odm, out_dir, photos, options, progress, info, should_cancel)


def _run_local(
    odm: OdmInstall,
    out_dir: Path,
    photos: Sequence[Path],
    options: dict[str, object],
    progress: Callable[[float, str], None],
    info: Callable[[str], None],
    should_cancel: Callable[[], bool] | None,
) -> TaskOutcome:
    project = out_dir / RESULTS
    left = 0 if odm.root is None else proc_tree.stop_leftovers(out_dir, odm.root)
    if left:  # Dīvi makes one set of maps at a time: these were left by an earlier start
        info(f"stopped {left} engine program(s) still working in this folder from an earlier start")
    odm_local.place_photos(photos, project / "images", info)
    outcome = odm_local.run(
        odm,
        out_dir,
        RESULTS,
        options,
        progress,
        should_cancel=should_cancel,
        log_file=project / "task_output.txt",
        photos=len(photos),
    )
    if outcome.completed and "end-with" not in options:  # stopped early: it goes on later
        odm_local.tidy(project)
    overviews.forget_stale(project)  # maps the engine made again keep no old reduced copies
    return outcome


def analysis_files(results_dir: Path) -> list[Path]:
    """The files the analysis wrote, also those in its sub-folders (heat, indices): only files,
    since a folder cannot be read for its checksum (Windows refuses with "access denied")."""
    found = (p for folder in (CANOPY_DIR, ANALYSIS_DIR) for p in (results_dir / folder).rglob("*"))
    return sorted(p for p in found if p.is_file())
