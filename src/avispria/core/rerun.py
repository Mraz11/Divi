# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Maps made again where the engine worked before: which of its steps can be kept (pure logic).

ODM skips every step whose output it finds in the folder, even when the step before it was made
again with other settings. Made again with other settings or other photos, a folder would hold
new maps from old parts (a surface model of the earlier point cloud, an orthophoto of the earlier
mesh), with no warning. So before each run Dīvi compares what it sends with what it sent the
last time (kept beside the maps) and tells the engine what to make again:

- nothing of an earlier run in the folder, or the same photos and settings of a run that
  stopped part-way: nothing; the engine goes on from where it stopped (as after the camera
  check);
- other settings, from a step on: from that step on (``rerun-from``); the camera positions and
  what else comes before it are kept;
- other photos, other camera settings, a finished run (its working files are removed when it
  finishes, so no step after the camera positions can be made again on its own), or an earlier
  run Dīvi did not record: everything (``rerun-all``).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

STAGES = (
    "dataset",
    "split",
    "merge",
    "opensfm",
    "openmvs",
    "odm_filterpoints",
    "odm_meshing",
    "mvs_texturing",
    "odm_georeferencing",
    "odm_dem",
    "odm_orthophoto",
    "odm_report",
    "odm_postprocess",
)
# how to run, not what to make: a change of these makes nothing again
CONTROL = ("end-with", "rerun", "rerun-all", "rerun-from", "no-gpu", "max-concurrency")
# the first step each setting changes (when unsure, the earlier one); a setting not listed here
# changes the camera positions or everything: the whole run is made again
STAGE_OF: dict[str, str] = {
    "pc-quality": "openmvs",
    "pc-skip-geometric": "openmvs",
    "pc-filter": "openmvs",
    "pc-sample": "odm_filterpoints",
    "orthophoto-resolution": "odm_meshing",  # the 2.5D mesh the orthophoto is draped on
    "mesh-size": "odm_meshing",
    "mesh-octree-depth": "odm_meshing",
    "skip-3dmodel": "odm_meshing",
    "use-3dmesh": "odm_meshing",
    "texturing-keep-unseen-faces": "mvs_texturing",
    "texturing-single-material": "mvs_texturing",
    "texturing-skip-global-seam-leveling": "mvs_texturing",
    "dtm": "odm_georeferencing",  # a ground model turns on the classification of the points
    "pc-classify": "odm_georeferencing",
    "smrf-scalar": "odm_georeferencing",
    "smrf-slope": "odm_georeferencing",
    "smrf-threshold": "odm_georeferencing",
    "smrf-window": "odm_georeferencing",
    "pc-las": "odm_georeferencing",
    "pc-csv": "odm_georeferencing",
    "pc-ept": "odm_georeferencing",
    "pc-copc": "odm_georeferencing",
    "dsm": "odm_dem",
    "dem-resolution": "odm_dem",
    "dem-decimation": "odm_dem",
    "dem-euclidean-map": "odm_dem",
    "dem-gapfill-steps": "odm_dem",
    "cog": "odm_dem",
    "orthophoto-compression": "odm_orthophoto",
    "orthophoto-cutline": "odm_orthophoto",
    "orthophoto-kmz": "odm_orthophoto",
    "orthophoto-no-tiled": "odm_orthophoto",
    "orthophoto-png": "odm_orthophoto",
    "build-overviews": "odm_orthophoto",
    "skip-orthophoto": "odm_orthophoto",
    "skip-report": "odm_report",
}
WORDS = {
    "openmvs": "the point cloud",
    "odm_filterpoints": "the cleaning of the point cloud",
    "odm_meshing": "the surface the orthophoto is laid on",
    "mvs_texturing": "the colouring of that surface",
    "odm_georeferencing": "the placing on the map",
    "odm_dem": "the surface and ground models",
    "odm_orthophoto": "the orthophoto",
    "odm_report": "the engine's report",
}


@dataclass(frozen=True)
class EarlierRun:
    """What the engine left in a maps folder."""

    options: Mapping[str, object] | None  # what Dīvi sent then (None: not recorded)
    photos: Sequence[str] | None  # the names of the photos sent then
    finished: bool  # it finished, and its working files were removed


def first_changed(before: Mapping[str, object], now: Mapping[str, object]) -> str | None:
    """The first engine step a change of settings reaches (None: the same settings)."""
    changed = {k for k in {*before, *now} if before.get(k) != now.get(k)} - set(CONTROL)
    if not changed:
        return None
    return min((STAGE_OF.get(k, STAGES[0]) for k in changed), key=STAGES.index)


def rerun(
    earlier: EarlierRun | None,
    options: Mapping[str, object],
    photos: Sequence[str],
    *,
    resume: bool,
) -> tuple[dict[str, object], str]:
    """The engine options that make again what must be made again, and why in words ('' when
    the engine can go on as it is)."""
    if earlier is None:
        return {}, ""
    if earlier.options is None:
        if resume:  # a job of an earlier Dīvi, continued with its own settings
            return {}, ""
        return {"rerun-all": True}, (
            "this folder holds maps of an earlier run that Dīvi did not record: they are made "
            "again from the start"
        )
    if earlier.finished:
        return {"rerun-all": True}, "maps were made in this folder before: they are made again"
    if earlier.photos is not None and sorted(photos) != sorted(earlier.photos):
        return {"rerun-all": True}, (
            "other photos than the earlier run in this folder: everything is made again"
        )
    stage = first_changed(earlier.options, options)
    if stage is None:
        return {}, ""
    if STAGES.index(stage) <= STAGES.index("opensfm"):
        return {"rerun-all": True}, (
            "the settings of the camera positions changed since the earlier run in this folder: "
            "everything is made again"
        )
    return {"rerun-from": stage}, (
        f"the settings changed from {WORDS[stage]} on: that is made again, the camera "
        "positions found before are kept"
    )
