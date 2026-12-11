# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Making the maps with ODM on this computer: the photos prepared, what an earlier run left in
the folder kept or made again (core/rerun.py), and, when asked, the camera positions first.

**Cameras first.** Finding the camera positions takes a fifth to a third of a run (an hour and a
half for 419 photos on a 4-core laptop); the point cloud after it takes most of the rest. Asked to,
Dīvi stops the engine after the camera positions (``end-with opensfm``) and says how many photos
were placed, which were not, how well the model fits the photos and how far it is from the GPS,
so a flight that did not line up is seen before the long part. *Continue* goes on from there:
the engine keeps the camera positions.

Before each run Dīvi notes in ``results/divi_engine.json`` what it sends (settings and photos),
so the next run in the folder can tell what must be made again.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from avispria.adapters import safe_write
from avispria.adapters.engine import TaskOutcome
from avispria.adapters.odm_local import OdmInstall
from avispria.app import process_engines
from avispria.app.process_engines import RESULTS
from avispria.app.process_work import WorkRecord, prepare_photos, save_work
from avispria.core.quality import ReconstructionSummary, summarize_reconstruction
from avispria.core.rerun import EarlierRun, rerun

if TYPE_CHECKING:
    from avispria.app.process_workflow import ProcessRequest

ENGINE_RECORD = "divi_engine.json"
CAMERAS_STAGE = "opensfm"
CAMERAS = "CAMERAS"  # the status of a run that stopped after the camera positions
STATS = ("opensfm", "stats", "stats.json")
RECONSTRUCTION = ("opensfm", "reconstruction.json")
MAX_JSON_BYTES = 500 * 1024 * 1024
# what ODM writes in the folder, before and after its working files are removed
WORKING = ("opensfm", "odm_filterpoints", "odm_meshing", "odm_texturing_25d")
MAPS = ("odm_georeferencing", "odm_dem", "odm_orthophoto", "odm_report")
GAVE_UP = "Falling back to CPU"  # ODM, when OpenMVS failed on the graphics card


class Reporter(Protocol):
    def step(self, title: str) -> None: ...
    def info(self, text: str) -> None: ...
    def warn(self, text: str) -> None: ...
    def progress(self, percent: float, status: str) -> None: ...


@dataclass(frozen=True)
class CameraCheck:
    """The camera positions, for a look before the point cloud."""

    summary: ReconstructionSummary
    not_placed: list[str]  # photos the engine could not place

    def record(self) -> dict[str, object]:
        return {"not_placed": self.not_placed}


def _json(path: Path) -> Any:
    try:
        if not path.is_file() or path.stat().st_size > MAX_JSON_BYTES:
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def earlier_run(project: Path) -> EarlierRun | None:
    """What an earlier run left in ODM's folder ``project`` (None: nothing)."""
    working = any((project / d).is_dir() for d in WORKING)
    if not working and not any((project / d).is_dir() for d in MAPS):
        return None
    sent = _json(project / ENGINE_RECORD)
    sent = sent if isinstance(sent, dict) else {}
    options = sent.get("options")
    photos = sent.get("photos")
    return EarlierRun(
        options if isinstance(options, dict) else None,
        [str(p) for p in photos] if isinstance(photos, list) else None,
        finished=not (project / "opensfm").is_dir(),
    )


def placed_photos(project: Path) -> set[str] | None:
    """The photos in the engine's reconstruction (every part of it), or None if unreadable."""
    found = _json(project.joinpath(*RECONSTRUCTION))
    if not isinstance(found, list):
        return None
    return {
        str(name)
        for part in found
        if isinstance(part, dict) and isinstance(part.get("shots"), dict)
        for name in part["shots"]
    }


def camera_check(project: Path, photos: Sequence[str], gsd_cm: float | None) -> CameraCheck:
    """How the camera positions came out, from OpenSfM's own statistics and reconstruction."""
    stats = _json(project.joinpath(*STATS))
    summary = summarize_reconstruction(stats if isinstance(stats, dict) else {}, gsd_cm)
    placed = placed_photos(project)
    not_placed = [] if placed is None else sorted(set(photos) - placed)
    if summary.photos_total is None and placed is not None:  # no statistics: count the shots
        found = len(set(photos) & placed)
        summary = summarize_reconstruction(
            {
                "reconstruction_statistics": {
                    "initial_shots_count": len(photos),
                    "reconstructed_shots_count": found,
                }
            },
            gsd_cm,
        )
    return CameraCheck(summary, not_placed)


def _gave_up_on_card(project: Path) -> bool:
    """Whether ODM tried the graphics card for the depth maps and went back to the processor."""
    try:
        with (project / "task_output.txt").open(encoding="utf-8", errors="replace") as log:
            return any(GAVE_UP in line for line in log)
    except OSError:
        return False


def make_here(
    odm: OdmInstall,
    req: ProcessRequest,
    record: WorkRecord,
    files: Sequence[Path],
    options: dict[str, object],
    rep: Reporter,
    upload_dir: Path,
    gsd_cm: float | None,
) -> tuple[TaskOutcome, CameraCheck | None]:
    """Make the maps in ``req.out_dir/results`` (or only the camera positions, when asked and
    not done yet): the engine's outcome, and the camera check when it stopped after them."""
    to_send = list(files)
    if req.resize_mp is not None:
        rep.step("Preparing photos")
        to_send = prepare_photos(files, req.folder, upload_dir, req.resize_mp, rep.info)
    project = req.out_dir / RESULTS
    names = [p.name for p in to_send]
    extra, why = rerun(earlier_run(project), options, names, resume=req.resume)
    if why:
        rep.info(why)
    first = req.cameras_first and not record.reached("cameras")
    if first:
        extra["end-with"] = CAMERAS_STAGE
    project.mkdir(parents=True, exist_ok=True)
    safe_write.write_text(
        project / ENGINE_RECORD, json.dumps({"options": options, "photos": sorted(names)}, indent=1)
    )
    rep.step("Camera positions" if first else "Processing")
    if first:
        rep.info("the engine stops after them, for a check before the point cloud")
    outcome = process_engines.run_local(
        odm,
        req.out_dir,
        to_send,
        {**options, **extra},
        rep.progress,
        rep.info,
        None if req.cancel is None else req.cancel.is_set,
    )
    if _gave_up_on_card(project):
        rep.warn(
            "the NVIDIA card could not make the depth maps (its driver may be too old, or it "
            "has too little memory): the processor made them, more slowly. Update the NVIDIA "
            "driver for the next run."
        )
    if not outcome.completed:
        return outcome, None
    if first:
        save_work(req.out_dir, record, "cameras")
        check = camera_check(project, names, gsd_cm)
        return replace(outcome, completed=False, status=CAMERAS), check
    save_work(req.out_dir, record, "downloaded")  # the maps are where Dīvi reads them
    shutil.rmtree(upload_dir, ignore_errors=True)
    return outcome, None
