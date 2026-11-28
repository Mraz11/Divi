# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How far OpenDroneMap has got, read from its log, with the time left where it can be told.

ODM announces its stages ("Running opensfm stage"). The first long one, matching the photos and
finding the camera positions, can take an hour on a laptop, so inside it the counts OpenSfM
writes are followed too: features found in each photo, photo pairs matched, photos placed in
the reconstruction. From how fast the count grows, the time left is estimated. A step without
counts says how long it has been running, so a long step never looks stuck.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass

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


class LogProgress:
    """Feed it ODM's log lines; ``now()`` says where the run is and, if it can, the time left."""

    def __init__(self, photos: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.photos = photos
        self.clock = clock
        self.part = Part(0.0, 0.0, "starting", since=clock())

    def _begin(self, start: float, end: float, words: str, unit: str = "", total: int = 0) -> None:
        self.part = Part(start, end, words, unit, total, 0, self.clock())

    def feed(self, line: str) -> bool:
        """Read one line; whether the step changed (a new stage or command)."""
        if (found := STAGE.search(line)) and found.group(1) in STAGES:
            at, words = STAGES[found.group(1)]
            self._begin(at, at, words)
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
        enough = done >= max(3, part.total // 50) and spent >= 20
        if enough and done < part.total:
            words += f", about {duration((part.total - done) * spent / done)} left"
        return percent, words
