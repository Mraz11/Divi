# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A stand-in for OpenDroneMap's run.py: the same arguments, the same log lines, the same folders.

``FAKE_ODM_MODE``: complete (default), fail (runs out of memory while texturing), hang (starts a
program of its own, as ODM does, then waits to be stopped; the program's number is written to
``<project>/fake_child.pid``), killed (ends at once without a message, as when ended in the Task
Manager). With ``FAKE_ODM_DEPTH_S`` set it writes OpenMVS's depth maps, one every that many
seconds, as the real one does while silent. Each run appends its arguments to
``<project>/fake_odm_runs.txt``; a run in a folder where an earlier one stopped skips the
finished stages, as ODM does, unless ``--rerun-all`` or ``--rerun-from`` says otherwise;
``--end-with`` stops after that stage. Inside the opensfm stage it writes OpenSfM's own lines
(features per photo, the photo pairs, the reconstruction) and files (``stats/stats.json``,
``reconstruction.json`` with every photo but those named in ``FAKE_ODM_UNPLACED``).
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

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
STATS = Path(__file__).resolve().parents[1] / "fixtures" / "odx" / "stats_brighton_standard.json"


def depth_maps(project: Path, names: list[str], wait_s: float) -> None:
    """What OpenMVS leaves while it is silent: one depth map per photo, one after another."""
    base = project / "opensfm" / "undistorted"
    (base / "images").mkdir(parents=True, exist_ok=True)
    (base / "openmvs" / "depthmaps").mkdir(parents=True, exist_ok=True)
    for name in names:
        (base / "images" / f"{name}.tif").write_bytes(b"")
    for n in range(len(names)):
        time.sleep(wait_s)
        (base / "openmvs" / "depthmaps" / f"depth{n:04d}.dmap").write_bytes(b"")
    time.sleep(wait_s)
    (base / "openmvs" / "scene_dense.mvs").write_bytes(b"")  # merged: now it filters
    time.sleep(wait_s)


def opensfm_lines(project: Path, names: list[str]) -> None:
    """What OpenSfM writes while it finds features, matches pairs and places the photos."""
    tool = '"C:\\ODM\\SuperBuild\\install\\bin\\opensfm\\bin\\opensfm"'
    where = f'"{project / "opensfm"}"'
    stamp = "2026-01-01 10:00:00,000"
    print(f"[INFO]    running {tool} detect_features {where}", flush=True)
    for name in names:
        print(f"{stamp} INFO: Extracting ROOT_DSPSIFT features for image {name}", flush=True)
    pairs = list(itertools.pairwise(names))
    print(f"[INFO]    running {tool} match_features {where}", flush=True)
    print(f"{stamp} INFO: Matching {len(pairs)} image pairs", flush=True)
    for one, two in pairs:
        print(f"{stamp} DEBUG: Matching {one} and {two}.  Matcher: FLANN Matches: 9", flush=True)
    print(f"[INFO]    running {tool} reconstruct {where}", flush=True)
    if len(names) >= 2:
        print(f"{stamp} INFO: Starting reconstruction with {names[0]} and {names[1]}", flush=True)
    for name in names[2:]:
        print(f"{stamp} INFO: Adding {name} to the reconstruction", flush=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-path", required=True)
    parser.add_argument("name")
    args, rest = parser.parse_known_args()
    project = Path(args.project_path) / args.name
    mode = os.environ.get("FAKE_ODM_MODE", "complete")
    print("[INFO]    Initializing ODM 3.6.2 - now", flush=True)
    with (project / "fake_odm_runs.txt").open("a", encoding="utf-8") as runs:
        runs.write(" ".join(rest) + "\n")
    photos = sorted((project / "images").glob("*"))
    if not photos:
        print("[ERROR]   No images found", flush=True)
        return 1
    control = argparse.ArgumentParser()
    control.add_argument("--end-with")
    control.add_argument("--rerun-from")
    control.add_argument("--rerun-all", action="store_true")
    how, _ = control.parse_known_args(rest)
    done = project / "fake_done.txt"
    finished = set(done.read_text(encoding="utf-8").split()) if done.is_file() else set()
    if how.rerun_all:
        finished = set()
    elif how.rerun_from:
        finished -= set(STAGES[STAGES.index(how.rerun_from) :])
    done.write_text("".join(f"{s}\n" for s in STAGES if s in finished), encoding="utf-8")
    for stage in STAGES:
        if stage in finished:
            print(f"[INFO]    {stage} stage already done, skipping", flush=True)
            continue
        print(f"[INFO]    Running {stage} stage", flush=True)
        if stage == "openmvs" and os.environ.get("FAKE_ODM_GPU_FAILS"):
            print(
                "[WARNING] OpenMVS failed with GPU, is your graphics card driver up to date? "
                "Falling back to CPU.",
                flush=True,
            )
        if stage == "opensfm":
            (project / "opensfm" / "stats").mkdir(parents=True, exist_ok=True)
            opensfm_lines(project, [p.name for p in photos])
            unplaced = set(os.environ.get("FAKE_ODM_UNPLACED", "").split(","))
            shots = {p.name: {} for p in photos if p.name not in unplaced}
            (project / "opensfm" / "reconstruction.json").write_text(
                json.dumps([{"shots": shots, "points": {}}]), encoding="utf-8"
            )
            (project / "opensfm" / "stats" / "stats.json").write_bytes(STATS.read_bytes())
        if stage == "mvs_texturing" and mode == "fail":
            print(
                "[ERROR]   Whoops! You ran out of memory! Add more RAM to your computer", flush=True
            )
            print('File "C:\\ODM\\stages\\mvstex.py", line 119, in process', flush=True)
            return 3221226505 & 0xFF
        if stage == "openmvs" and os.environ.get("FAKE_ODM_DEPTH_S"):
            depth_maps(project, [p.name for p in photos], float(os.environ["FAKE_ODM_DEPTH_S"]))
        if stage == "openmvs" and mode == "killed":
            if os.name == "nt":
                os._exit(-1)  # what TerminateProcess leaves: 4294967295
            os.kill(os.getpid(), signal.SIGKILL)
        if stage == "openmvs" and mode == "hang":
            child = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(120)", str(project), os.getcwd()]
            )
            (project / "fake_child.pid").write_text(str(child.pid), encoding="utf-8")
            while True:
                time.sleep(0.1)
        with done.open("a", encoding="utf-8") as handle:
            handle.write(stage + "\n")
        print(f"[INFO]    Finished {stage} stage", flush=True)
        if stage == how.end_with:
            print("[INFO]    ODM app finished - now", flush=True)
            return 0
    for rel, data in (
        ("odm_orthophoto/odm_orthophoto.tif", b"fake orthophoto"),
        ("odm_georeferencing/odm_georeferenced_model.laz", b"fake laz"),
        ("odm_report/stats.json", STATS.read_bytes()),
    ):
        (project / rel).parent.mkdir(parents=True, exist_ok=True)
        (project / rel).write_bytes(data)
    print("[INFO]    ODM app finished - now", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
