# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How far OpenDroneMap has got, read from its log, with the time left where it can be told.

ODM announces its stages ("Running opensfm stage"). The first long one, matching the photos and
finding the camera positions, can take an hour on a laptop, so inside it the counts OpenSfM
writes are followed too: features found in each photo, photo pairs matched, photos placed in
the reconstruction. The dense point cloud takes longer still and OpenMVS writes nothing while it
makes its depth maps, merges and filters them, so those are followed in their folder
(``depth_map_counts``). From how fast a
count grows, the time left is estimated. A step without counts says how long it has been
running, so a long step never looks stuck. ``timeline`` says how long each stage took, and
``cloud_parts`` how long the depth maps, their merging and the filtering took inside the point
cloud step.
"""

from __future__ import annotations

import os
import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

STAGE = re.compile(r"Running (\w+) stage")
# where each stage starts, in percent of the whole run, and what it does in words
STAGES: dict[str, tuple[float, str]] = {
    "dataset": (0, "reading the photos"),
    "split": (4, "reading the photos"),
    "merge": (4, "reading the photos"),
    "opensfm": (5, "matching the photos and finding the camera positions"),
    "openmvs": (25, "building the dense point cloud"),
    "odm_filterpoints": (50, "cleaning the point cloud"),
    "odm_meshing": (52, "building the surface"),
    "mvs_texturing": (60, "colouring the surface with the photos"),
    "odm_georeferencing": (70, "placing the model on the map"),
    "odm_dem": (80, "making the surface and ground models"),
    "odm_orthophoto": (90, "making the orthophoto"),
    "odm_report": (98, "writing the engine's report"),
    "odm_postprocess": (99, "finishing"),
}
COMMAND = re.compile(r"opensfm\"? (\w+) ")  # ODM: running "...\opensfm" detect_features "..."
# OpenSfM's commands inside the opensfm stage: from, to (percent), words, what is counted
STEPS: dict[str, tuple[float, float, str, str]] = {
    "extract_metadata": (5, 5, "reading the photos' metadata", ""),
    "detect_features": (5, 12, "finding features in the photos", "photos"),
    "match_features": (12, 19, "matching photo pairs", "pairs"),
    "create_tracks": (19, 19, "linking the matches", ""),
    "reconstruct": (19, 24, "finding the camera positions", "photos placed"),
    "undistort": (24, 25, "preparing the photos for the point cloud", ""),
}
FEATURES = re.compile(r"(?:Extracting|Skip recomputing) \w+ features for image ")
PAIRS = re.compile(r"Matching (\d+) image pairs")
PAIR = re.compile(r"DEBUG: Matching \S+ and \S+\.")
FIRST_PAIR = re.compile(r"Starting reconstruction with \S+ and \S+")
ADDED = re.compile(r"Adding (.+) to the reconstruction")
MINUTE = 60.0
# inside the openmvs stage (25-50%): the depth maps, one per photo, then merging them
DEPTH_MAPS = (25.0, 46.0, "making depth maps", "photos")
MERGING = (46.0, 46.0, "merging the depth maps into the point cloud")
FILTERING = (48.0, 48.0, "filtering the dense point cloud")  # after it, ODM's next stage
UNDISTORTED = ("opensfm", "undistorted")
CLOUD_PARTS = (DEPTH_MAPS[2], MERGING[2], FILTERING[2])


def _count(folder: Path, prefix: str, suffix: str) -> int:
    try:
        with os.scandir(folder) as found:
            return sum(1 for e in found if e.name.startswith(prefix) and e.name.endswith(suffix))
    except OSError:
        return 0


def depth_map_counts(project: Path) -> tuple[int, int, bool]:
    """(depth maps written, photos to make them for, whether they are merged) in ODM's project
    folder ``project``. Merged: the dense scene is written and OpenMVS filters it."""
    base = project.joinpath(*UNDISTORTED)
    done = _count(base / "openmvs" / "depthmaps", "depth", ".dmap")
    merged = (base / "openmvs" / "scene_dense.mvs").is_file()
    return done, _count(base / "images", "", ""), merged


def duration(seconds: float) -> str:
    """'under a minute', '12 min', '1 h 05 min'."""
    minutes = round(seconds / MINUTE)
    if minutes < 1:
        return "under a minute"
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h {minutes % 60:02d} min"


@dataclass
class Part:
    """One step: where it lies in the bar, and how far it has got."""

    start: float
    end: float
    words: str
    unit: str = ""
    total: int = 0
    done: int = 0
    since: float = 0.0
    base: int = 0  # already done when the step began (a continued job): not in the rate


class LogProgress:
    """Feed it ODM's log lines; ``now()`` says where the run is and, if it can, the time left."""

    def __init__(self, photos: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.photos = photos
        self.clock = clock
        self.part = Part(0.0, 0.0, "starting", since=clock())
        self.stage = ""
        self.stages: list[tuple[str, float]] = []  # (words, when it began)
        self.inside: list[tuple[str, float]] = []  # parts of the point cloud step, likewise

    def _begin(self, start: float, end: float, words: str, unit: str = "", total: int = 0) -> None:
        self.part = Part(start, end, words, unit, total, 0, self.clock())
        if words in CLOUD_PARTS:
            self.inside.append((words, self.part.since))

    def feed(self, line: str) -> bool:
        """Read one line; whether the step changed (a new stage or command)."""
        if (found := STAGE.search(line)) and found.group(1) in STAGES:
            self.stage = found.group(1)
            at, words = STAGES[self.stage]
            self._begin(at, at, words)
            if not self.stages or self.stages[-1][0] != words:
                self.stages.append((words, self.clock()))
            return True
        if (found := COMMAND.search(line)) and found.group(1) in STEPS:
            start, end, words, unit = STEPS[found.group(1)]
            total = self.photos if unit in ("photos", "photos placed") else 0
            self._begin(start, end, words, unit, total)
            return True
        part = self.part
        if part.unit == "photos" and FEATURES.search(line):
            part.done += 1
        elif part.unit == "pairs" and (found := PAIRS.search(line)):
            part.total, part.done, part.since = int(found.group(1)), 0, self.clock()
        elif part.unit == "pairs" and PAIR.search(line):
            part.done += 1
        elif part.unit == "photos placed" and FIRST_PAIR.search(line):
            part.done += 2
        elif part.unit == "photos placed" and (found := ADDED.search(line)):
            part.done += found.group(1).count(" and ") + 1
        return False

    def depth_maps(self, done: int, total: int, merged: bool = False) -> bool:
        """The depth maps in their folder (OpenMVS writes nothing to the log meanwhile), then
        merging them, then filtering the merged cloud; whether the step changed."""
        if self.stage != "openmvs" or total <= 0 or self.part.words == FILTERING[2]:
            return False
        if merged:
            self._begin(*FILTERING)
            return True
        if self.part.words == MERGING[2]:
            return False
        if done >= total:
            self._begin(*MERGING)
            return True
        began = self.part.unit != DEPTH_MAPS[3]
        if began:
            self._begin(*DEPTH_MAPS, total=total)
            self.part.base = done
        self.part.done, self.part.total = done, total
        return began

    def cloud_parts(self) -> list[tuple[str, float]]:
        """Inside the point cloud step, as its folder showed it: (words, seconds) of the depth
        maps, their merging and the filtering; the last up to the next stage (or now)."""
        if not self.inside:
            return []
        last = self.inside[-1][1]
        after = [when for _, when in self.stages if when > last]
        ends = [when for _, when in self.inside[1:]] + [after[0] if after else self.clock()]
        return [(words, end - began) for (words, began), end in zip(self.inside, ends, strict=True)]

    def timeline(self) -> list[tuple[str, float]]:
        """How long each stage took, in order: (words, seconds); the last up to now. Empty
        when the run was stopped before ODM named its first stage."""
        if not self.stages:
            return []
        ends = [when for _, when in self.stages[1:]] + [self.clock()]
        return [(words, end - began) for (words, began), end in zip(self.stages, ends, strict=True)]

    def now(self) -> tuple[float, str]:
        """(percent of the whole run, words for the screen)."""
        part, spent = self.part, self.clock() - self.part.since
        if part.total <= 0:
            percent = part.start
            words = part.words
            if spent >= MINUTE:
                words += f" ({duration(spent)} so far)"
            return percent, words
        done = min(part.done, part.total)
        percent = part.start + (part.end - part.start) * done / part.total
        words = f"{part.words}: {done} of {part.total} {part.unit}"
        made = done - part.base  # in this step: what the rate is measured on
        enough = made >= max(3, part.total // 50) and spent >= 20
        if enough and done < part.total:
            words += f", about {duration((part.total - done) * spent / made)} left"
        return percent, words


def engine_times(steps: Sequence[Mapping[str, object]]) -> list[tuple[str, str, bool]]:
    """Where the time went: (step, how long, whether it was the longest), for the engine's steps
    of half a minute or more, in order."""
    shown = [(str(s.get("step", "")), float(str(s.get("seconds") or 0))) for s in steps]
    shown = [(step, seconds) for step, seconds in shown if seconds >= 30]
    longest = max((seconds for _, seconds in shown), default=0)
    return [
        (step[:1].upper() + step[1:], duration(seconds), seconds == longest)
        for step, seconds in shown
    ]
