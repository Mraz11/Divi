# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A stand-in for OpenDroneMap's run.py: the same arguments, the same log lines, the same folders.

``FAKE_ODM_MODE``: complete (default), fail (runs out of memory while texturing), hang (waits to
be stopped). Each run appends its arguments to ``<project>/fake_odm_runs.txt``; a run in a folder
where an earlier one stopped skips the finished stages, as ODM does.
"""

from __future__ import annotations

import argparse
import os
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
    done = project / "fake_done.txt"
    finished = set(done.read_text(encoding="utf-8").split()) if done.is_file() else set()
    for stage in STAGES:
        if stage in finished:
            print(f"[INFO]    {stage} stage already done, skipping", flush=True)
            continue
        print(f"[INFO]    Running {stage} stage", flush=True)
        if stage == "opensfm":
            (project / "opensfm").mkdir(exist_ok=True)
            (project / "opensfm" / "reconstruction.json").write_text("[]", encoding="utf-8")
        if stage == "mvs_texturing" and mode == "fail":
            print(
                "[ERROR]   Whoops! You ran out of memory! Add more RAM to your computer", flush=True
            )
            print('File "C:\\ODM\\stages\\mvstex.py", line 119, in process', flush=True)
            return 3221226505 & 0xFF
        if stage == "openmvs" and mode == "hang":
            while True:
                time.sleep(0.1)
        with done.open("a", encoding="utf-8") as handle:
            handle.write(stage + "\n")
        print(f"[INFO]    Finished {stage} stage", flush=True)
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
