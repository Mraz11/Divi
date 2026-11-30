# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Reading how far OpenDroneMap has got from its log (lines as ODM 3.6.2 writes them)."""

from __future__ import annotations

from pathlib import Path

from avispria.adapters.odm_progress import (
    LogProgress,
    depth_map_counts,
    duration,
    engine_times,
)

TOOL = '"C:\\Users\\me\\ODM-3.6.2\\SuperBuild\\install\\bin\\opensfm\\bin\\opensfm"'
WHERE = '"C:\\maps\\results\\opensfm"'
STAMP = "2026-11-29 02:21:43,386"


class Clock:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


def test_durations_read_naturally() -> None:
    assert duration(20) == "under a minute"
    assert duration(12 * 60) == "12 min"
    assert duration(65 * 60) == "1 h 05 min"


def test_stages_and_the_time_spent_in_a_long_one() -> None:
    clock = Clock()
    where = LogProgress(419, clock)
    assert where.feed("[INFO]    Running openmvs stage")
    assert where.now() == (25, "building the dense point cloud")
    clock.t += 14 * 60
    assert where.now() == (25, "building the dense point cloud (14 min so far)")
    assert not where.feed("[INFO]    Running a_stage_dvi_does_not_know stage")


def test_features_are_counted_and_the_time_left_estimated() -> None:
    clock = Clock()
    where = LogProgress(400, clock)
    where.feed("[INFO]    Running opensfm stage")
    assert where.feed(f"[INFO]    running {TOOL} detect_features {WHERE}")
    for n in range(100):
        clock.t += 3.0
        where.feed(f"{STAMP} INFO: Extracting ROOT_DSPSIFT features for image DJI_{n:04d}.JPG")
    percent, words = where.now()
    assert percent == 5 + 7 * 100 / 400
    # 100 photos in 5 minutes: 300 more take about 15
    assert words == "finding features in the photos: 100 of 400 photos, about 15 min left"


def test_pairs_and_the_reconstruction_are_counted() -> None:
    clock = Clock()
    where = LogProgress(6, clock)
    where.feed(f"[INFO]    running {TOOL} match_features {WHERE}")
    where.feed(f"{STAMP} INFO: Matching 4420 image pairs")
    where.feed(f"{STAMP} INFO: Computing pair matching with 8 processes")
    for _ in range(1330):
        where.feed(
            f"{STAMP} DEBUG: Matching DJI_1.JPG and DJI_2.JPG.  Matcher: FLANN (symmetric) "
            "T-desc: 2.423 Matches: FAILED"
        )
    assert where.now()[1] == "matching photo pairs: 1330 of 4420 pairs"  # too soon to tell
    clock.t += 5 * 60
    assert where.now()[1].endswith(", about 12 min left")
    where.feed(f"[INFO]    running {TOOL} reconstruct {WHERE}")
    where.feed(f"{STAMP} INFO: Starting reconstruction with DJI_1.JPG and DJI_2.JPG")
    where.feed(f"{STAMP} INFO: Adding DJI_3.JPG and DJI_4.JPG to the reconstruction")
    where.feed(f"{STAMP} INFO: Adding DJI_5.JPG to the reconstruction")
    assert where.now() == (19 + 5 * 5 / 6, "finding the camera positions: 5 of 6 photos placed")
    where.feed(f"[INFO]    running {TOOL} create_tracks {WHERE}")
    assert where.now() == (19, "linking the matches")


def test_lines_of_another_step_do_not_count() -> None:
    where = LogProgress(10, Clock())
    where.feed(f"[INFO]    running {TOOL} reconstruct {WHERE}")
    where.feed(f"{STAMP} INFO: Extracting ROOT_DSPSIFT features for image DJI_1.JPG")
    where.feed(f"{STAMP} INFO: Matching 50 image pairs")
    assert where.now() == (19, "finding the camera positions: 0 of 10 photos placed")


def test_depth_maps_are_counted_in_their_folder(tmp_path: Path) -> None:
    assert depth_map_counts(tmp_path) == (0, 0, False)  # nothing there yet
    base = tmp_path / "opensfm" / "undistorted"
    (base / "images").mkdir(parents=True)
    (base / "openmvs" / "depthmaps").mkdir(parents=True)
    for n in range(5):
        (base / "images" / f"DJI_{n:04d}.JPG.tif").write_bytes(b"")
    for n in range(2):
        (base / "openmvs" / "depthmaps" / f"depth{n:04d}.dmap").write_bytes(b"")
    (base / "openmvs" / "depthmaps" / "depth0002.dmap.tmp").write_bytes(b"")  # being written
    assert depth_map_counts(tmp_path) == (2, 5, False)
    (base / "openmvs" / "scene_dense.mvs").write_bytes(b"")
    assert depth_map_counts(tmp_path) == (2, 5, True)


def test_depth_maps_move_the_bar_while_openmvs_is_silent() -> None:
    clock = Clock()
    where = LogProgress(419, clock)
    assert not where.depth_maps(10, 419)  # not in the dense point cloud stage yet
    where.feed("[INFO]    Running openmvs stage")
    clock.t += 60
    assert where.depth_maps(53, 419)  # a continued job: 53 were made before
    assert not where.depth_maps(53, 419)
    clock.t += 30 * 60
    assert not where.depth_maps(211, 419)
    percent, words = where.now()
    assert percent == 25 + 21 * 211 / 419
    # 158 made in 30 min: 208 more take about 39
    assert words == "making depth maps: 211 of 419 photos, about 39 min left"
    assert where.depth_maps(419, 419)
    assert where.now() == (46, "merging the depth maps into the point cloud")
    assert not where.depth_maps(419, 419) and not where.depth_maps(0, 0)
    clock.t += 67 * 60
    assert where.depth_maps(419, 419, merged=True)
    assert where.now() == (48, "filtering the dense point cloud")
    clock.t += 10 * 60
    assert where.now() == (48, "filtering the dense point cloud (10 min so far)")
    assert not where.depth_maps(419, 419, merged=True)
    # how long each part took: the filtering up to now, then up to the next stage
    assert where.cloud_parts() == [
        ("making depth maps", 30 * 60.0),
        ("merging the depth maps into the point cloud", 67 * 60.0),
        ("filtering the dense point cloud", 10 * 60.0),
    ]
    where.feed("[INFO]    Running odm_filterpoints stage")
    clock.t += 5 * 60
    assert where.cloud_parts()[-1] == ("filtering the dense point cloud", 10 * 60.0)
    assert LogProgress(5, clock).cloud_parts() == []
    # stopped before ODM named its first stage (a slow start, then Cancel)
    assert LogProgress(5, clock).timeline() == []


def test_each_stage_is_timed_and_the_longest_marked() -> None:
    clock = Clock()
    where = LogProgress(10, clock)
    where.feed("[INFO]    Running dataset stage")
    clock.t += 20
    where.feed("[INFO]    Running split stage")  # the same words: one row
    clock.t += 10
    where.feed("[INFO]    Running opensfm stage")
    clock.t += 83 * 60
    where.feed("[INFO]    Running openmvs stage")
    clock.t += 3 * 3600
    steps = where.timeline()
    assert steps == [
        ("reading the photos", 30.0),
        ("matching the photos and finding the camera positions", 83 * 60.0),
        ("building the dense point cloud", 3 * 3600.0),
    ]
    rows = engine_times([{"step": w, "seconds": s} for w, s in steps])
    assert rows == [
        ("Reading the photos", "under a minute", False),
        ("Matching the photos and finding the camera positions", "1 h 23 min", False),
        ("Building the dense point cloud", "3 h 00 min", True),
    ]
    assert engine_times([{"step": "finishing", "seconds": 2}]) == []  # under half a minute
