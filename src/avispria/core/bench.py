# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which engine settings make maps faster without changing what Dīvi measures (pure logic).

``divi bench`` makes the maps of one compact block of photos again and again (app/bench.py):
first with the preset as it is (the reference), then with one change at a time on top of it. A
change is kept when it saves at least a tenth of the reference's time and every measure stays
within the reference's limits:

| Measure | Limit against the reference |
|---|---|
| Photos placed | at most 1 percentage point fewer |
| Reprojection error | at most 10% higher |
| Canopy cover | within 1 percentage point |
| Trees found | within 3% |
| Median tree height | within 0.3 m |
| Area of the orthophoto | at most 1% smaller (no new holes) |

Every change is held to and timed against the same reference, so one run that went wrong (the
computer slept, or the run was stopped and continued) misjudges only itself. The changes kept
are then run together, held to the same limits: effects are not added up from separate runs.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class Change:
    key: str
    title: str
    options: dict[str, object]  # engine options, laid over the preset
    why: str


CHANGES: tuple[Change, ...] = (
    Change(
        "cloud-medium",
        "point cloud from quarter-size photos",
        {"pc-quality": "medium"},
        "depth maps from photos half as wide and high: a quarter of the pixels; a point about "
        "every 4 ground pixels, still finer than the 0.5 m grid Dīvi measures on",
    ),
    Change(
        "skip-geometric",
        "no second pass over the depth maps",
        {"pc-skip-geometric": True},
        "OpenMVS refines every depth map a second time against its neighbours",
    ),
    Change(
        "no-rolling-shutter",
        "no rolling-shutter correction",
        {"rolling-shutter": False},
        "the correction places every camera twice (27 of the 85 camera minutes on 419 photos)",
    ),
    Change(
        "sift",
        "plain SIFT features",
        {"feature-type": "sift"},
        "DSP-SIFT pools every feature over 10 scales",
    ),
    Change(
        "neighbours-10",
        "match each photo with its 10 nearest",
        {"matcher-neighbors": 10},
        "about 21 pairs per photo now",
    ),
    Change(
        "features-8000",
        "8,000 features per photo",
        {"min-num-features": 8000},
        "10,000 now: fewer to find and to match",
    ),
)
MORE: tuple[Change, ...] = (  # only when asked for (--try): riskier or smaller savings
    Change(
        "triangulation",
        "cameras placed all at once (triangulation)",
        {"sfm-algorithm": "triangulation"},
        "needs good GPS and gimbal angles; replaces the slow one-by-one placement",
    ),
    Change(
        "gapfill-1",
        "one gap-filling pass in the surface models",
        {"dem-gapfill-steps": 1},
        "three passes now",
    ),
    Change(
        "no-gpu",
        "depth maps on the processor only",
        {"no-gpu": True},
        "ODM asks OpenMVS for an NVIDIA card whenever it finds a CUDA driver file; this has the "
        "processor do the depth maps from the start",
    ),
)
BY_KEY = {c.key: c for c in (*CHANGES, *MORE)}
# the engine's steps as Dīvi names them (adapters/odm_progress.py), and inside the point cloud
CAMERAS = "matching the photos and finding the camera positions"
CLOUD = "building the dense point cloud"
CLOUD_PARTS = (
    ("making depth maps", "Depth maps"),
    ("merging the depth maps into the point cloud", "Merging"),
    ("filtering the dense point cloud", "Filtering"),
)


def options_of(changes: list[Change] | tuple[Change, ...]) -> dict[str, object]:
    """The engine options of several changes together, in order."""
    return {name: value for change in changes for name, value in change.options.items()}


def as_arguments(options: dict[str, object]) -> str:
    """Engine options as they are given on ODM's command line (a switch that is on: its name
    alone; one that is off: left out)."""
    said = []
    for name, value in options.items():
        if value is True:
            said.append(f"--{name}")
        elif value is False:
            said.append(f"(no --{name})")
        else:
            said.append(f"--{name} {value}")
    return " ".join(said)


@dataclass(frozen=True)
class Limits:
    placed_pt: float = 1.0
    reprojection_rel: float = 0.10
    cover_pt: float = 1.0
    trees_rel: float = 0.03
    height_m: float = 0.3
    ortho_rel: float = 0.01
    saving_rel: float = 0.10  # a change saving less than this is not worth its risk (run-to-run
    # differences of the same settings are a few percent)


@dataclass(frozen=True)
class Measure:
    """What one run took and what it gave."""

    completed: bool
    seconds: float
    steps: dict[str, float] = field(default_factory=dict)  # engine step: seconds
    photos_total: int | None = None
    photos_placed: int | None = None
    reprojection_px: float | None = None
    canopy_cover_pct: float | None = None
    trees: int | None = None
    tree_height_m: float | None = None  # median height of the trees found
    ortho_m2: float | None = None
    error: str = ""

    @property
    def placed_pct(self) -> float | None:
        if not self.photos_total or self.photos_placed is None:
            return None
        return self.photos_placed / self.photos_total * 100

    def record(self) -> dict[str, Any]:
        return asdict(self)

    @staticmethod
    def from_record(found: dict[str, Any]) -> Measure:
        known = {k: v for k, v in found.items() if k in Measure.__dataclass_fields__}
        return Measure(**known)


@dataclass(frozen=True)
class Verdict:
    kept: bool
    saved_pct: float  # of the run before it
    problems: list[str]


def judge(base: Measure, run: Measure, limits: Limits | None = None) -> Verdict:
    """Is ``run`` (the reference plus a change) worth keeping: faster than ``base``, the
    reference, by enough, and its maps within the limits of the reference's?"""
    limits = limits or Limits()
    if not run.completed:
        return Verdict(False, 0.0, [f"did not finish{': ' + run.error if run.error else ''}"])
    saved = (base.seconds - run.seconds) / base.seconds * 100 if base.seconds > 0 else 0.0
    problems: list[str] = []
    checks = (
        ("photos placed", base.placed_pct, run.placed_pct),
        ("reprojection error", base.reprojection_px, run.reprojection_px),
        ("canopy cover", base.canopy_cover_pct, run.canopy_cover_pct),
        ("trees", None if base.trees is None else float(base.trees), run.trees),
        ("tree height", base.tree_height_m, run.tree_height_m),
        ("orthophoto area", base.ortho_m2, run.ortho_m2),
    )
    for name, was, now in checks:
        if was is None:
            continue  # the reference has no such measure: nothing to hold the run to
        if now is None:
            problems.append(f"{name} not measured")
            continue
        if name == "photos placed" and now < was - limits.placed_pt:
            problems.append(f"photos placed {now:.1f}% (was {was:.1f}%)")
        elif name == "reprojection error" and now > was * (1 + limits.reprojection_rel):
            problems.append(f"reprojection error {now:.2f} px (was {was:.2f} px)")
        elif name == "canopy cover" and abs(now - was) > limits.cover_pt:
            problems.append(f"canopy cover {now:.1f}% (was {was:.1f}%)")
        elif name == "trees" and abs(now - was) > limits.trees_rel * max(was, 1.0):
            problems.append(f"{now:.0f} trees (was {was:.0f})")
        elif name == "tree height" and abs(now - was) > limits.height_m:
            problems.append(f"median tree height {now:.2f} m (was {was:.2f} m)")
        elif name == "orthophoto area" and now < was * (1 - limits.ortho_rel):
            problems.append(f"orthophoto {now / 1e4:.2f} ha (was {was / 1e4:.2f} ha)")
    if not problems and saved < limits.saving_rel * 100:
        problems.append(
            f"took {-saved:.0f}% longer" if saved < 0 else f"saves only {saved:.0f}% of the time"
        )
    return Verdict(not problems, round(saved, 1), problems)


def _minutes(seconds: float) -> str:
    return f"{seconds / 60:.0f} min"


def _number(value: float | None, digits: int = 1, unit: str = "") -> str:
    return "—" if value is None else f"{value:,.{digits}f}{unit}"


def _step(m: Measure, name: str) -> str:
    return "—" if name not in m.steps else _minutes(m.steps[name])


def table(rows: list[tuple[str, Measure, Verdict | None]]) -> str:
    """The bench as a Markdown table: one row per run, the reference first. Saved: of the
    reference's time. Cameras and point cloud: the engine's two longest steps."""
    head = (
        "| Run | Time | Saved | Cameras | Point cloud | Photos placed | Reprojection | "
        "Canopy cover | Trees | Tree height | Orthophoto | Kept |\n"
        "|---|---|---|---|---|---|---|---|---|---|---|---|\n"
    )
    lines = []
    for name, m, verdict in rows:
        kept = "reference" if verdict is None else ("yes" if verdict.kept else "no")
        saved = "" if verdict is None else f"{verdict.saved_pct:.0f}%"
        why = "" if verdict is None or verdict.kept else f": {'; '.join(verdict.problems)}"
        lines.append(
            f"| {name} | {_minutes(m.seconds)} | {saved} | {_step(m, CAMERAS)} | "
            f"{_step(m, CLOUD)} | {_number(m.placed_pct, 1, '%')} | "
            f"{_number(m.reprojection_px, 2, ' px')} | {_number(m.canopy_cover_pct, 1, '%')} | "
            f"{_number(None if m.trees is None else float(m.trees), 0)} | "
            f"{_number(m.tree_height_m, 2, ' m')} | "
            f"{_number(None if m.ortho_m2 is None else m.ortho_m2 / 1e4, 2, ' ha')} | "
            f"{kept}{why} |"
        )
    return head + "\n".join(lines) + "\n"


def cloud_table(rows: list[tuple[str, Measure, Verdict | None]]) -> str:
    """Inside the point cloud step, for the runs where it was timed (empty when none was)."""
    timed = [(name, m) for name, m, _ in rows if any(k in m.steps for k, _ in CLOUD_PARTS)]
    if not timed:
        return ""
    head = "| Run | " + " | ".join(title for _, title in CLOUD_PARTS) + " |\n"
    head += "|---" * (len(CLOUD_PARTS) + 1) + "|\n"
    lines = [
        f"| {name} | " + " | ".join(_step(m, key) for key, _ in CLOUD_PARTS) + " |"
        for name, m in timed
    ]
    return head + "\n".join(lines) + "\n"
