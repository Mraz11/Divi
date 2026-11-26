# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Trees corrected by hand: tops added, removed or moved, and values set (height, crown, stem).

The automatic trees are never changed on disk; the corrections are a list of steps replayed on
them each time the analysis runs, so they survive a rerun (and a new flight of the same site).
A step names its tree by where it stands, not by a number, because the numbers change when the
maps are made again: the tree nearest to that place (within its crown, or 2 m) is the one meant.
A step that finds no tree there is counted, not guessed.

Values set by hand are taken as measured: a height measured in the field replaces the model's
(and is not corrected again), a stem diameter (DBH) lets the biomass use it instead of
predicting it from the crown.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray

MATCH_M = 2.0  # a step reaches a tree whose top is this close, or within its crown
ADDED_IDS = 100_000  # trees added by hand are numbered from here, apart from the automatic ones
RAYS = 8  # directions walked out from a top to find its crown's edge
EDGE_SHARE = 0.5  # the crown ends where the canopy falls below this share of the top's height
MAX_RADIUS_M = 15.0

Kind = Literal["add", "remove", "move", "set", "field"]  # field: set if a tree is there, else add
SETTABLE = ("height_m", "diameter_m", "dbh_cm", "species", "notes")


@dataclass(frozen=True)
class Tree:
    id: int
    x: float  # map coordinates of the top (metres)
    y: float
    height_m: float
    diameter_m: float  # of the crown
    source: str = "auto"  # auto, edited (by hand) or added (by hand)
    crown_id: int = 0  # its outline in the crown grid (0: none, e.g. added by hand)
    dbh_cm: float | None = None  # stem diameter at breast height, measured
    species: str = ""
    notes: str = ""
    height_measured: bool = False
    diameter_set: bool = False


@dataclass(frozen=True)
class Step:
    kind: Kind
    x: float  # the tree meant (for "add": where the new tree stands)
    y: float
    to_x: float | None = None  # "move": the new place
    to_y: float | None = None
    values: Mapping[str, Any] = field(default_factory=dict)  # add, set, field: SETTABLE keys


@dataclass(frozen=True)
class Applied:
    trees: list[Tree]
    added: int = 0
    removed: int = 0
    moved: int = 0
    changed: int = 0
    unmatched: int = 0  # steps that found no tree where they point (maps made again)

    @property
    def edits(self) -> int:
        return self.added + self.removed + self.moved + self.changed

    def record(self) -> dict[str, int]:
        return {
            "added": self.added,
            "removed": self.removed,
            "moved": self.moved,
            "changed": self.changed,
            "not_found": self.unmatched,
        }


Measure = Callable[[float, float], tuple[float, float]]  # (x, y) -> (height, crown diameter)


def nearest(trees: Sequence[Tree], x: float, y: float, reach_m: float = MATCH_M) -> int | None:
    """The index of the tree a click or a step at (x, y) means, if any."""
    best, best_d = None, float("inf")
    for i, t in enumerate(trees):
        d = float(np.hypot(t.x - x, t.y - y))
        if d <= max(reach_m, t.diameter_m / 2) and d < best_d:
            best, best_d = i, d
    return best


def _set(tree: Tree, values: Mapping[str, Any]) -> Tree:
    changes: dict[str, Any] = {}
    for key in SETTABLE:
        if key not in values:
            continue
        value = values[key]
        if key in ("species", "notes"):
            changes[key] = str(value or "").strip()
        elif value is None or value == "":
            changes[key] = None if key == "dbh_cm" else getattr(tree, key)
            if key == "height_m":
                changes["height_measured"] = False
            if key == "diameter_m":
                changes["diameter_set"] = False
        else:
            number = float(value)
            if not np.isfinite(number) or number <= 0:
                raise ValueError(f"{key} must be a positive number (not {value!r})")
            changes[key] = number
            if key == "height_m":
                changes["height_measured"] = True
            if key == "diameter_m":
                changes["diameter_set"] = True
    return replace(tree, **changes)


def apply_steps(auto: Sequence[Tree], steps: Sequence[Step], measure: Measure) -> Applied:
    """The trees after the hand corrections, replayed in order on the automatic ones."""
    trees = list(auto)
    next_id = max([ADDED_IDS - 1, *(t.id for t in trees)]) + 1
    counts = {"added": 0, "removed": 0, "moved": 0, "changed": 0, "unmatched": 0}
    for step in steps:
        found = None if step.kind == "add" else nearest(trees, step.x, step.y)
        if step.kind == "add" or (step.kind == "field" and found is None):
            height, diameter = measure(step.x, step.y)
            tree = Tree(next_id, step.x, step.y, height, diameter, source="added")
            trees.append(_set(tree, step.values))
            next_id += 1
            counts["added"] += 1
            continue
        if found is None:
            counts["unmatched"] += 1
            continue
        tree = trees[found]
        if step.kind == "remove":
            trees.pop(found)
            counts["removed"] += 1
            continue
        if step.kind == "move" and step.to_x is not None and step.to_y is not None:
            height, diameter = measure(step.to_x, step.to_y)
            tree = replace(
                tree,
                x=step.to_x,
                y=step.to_y,
                height_m=tree.height_m if tree.height_measured else height,
                diameter_m=tree.diameter_m if tree.diameter_set else diameter,
            )
            counts["moved"] += 1
        elif step.kind in ("set", "field"):
            tree = _set(tree, step.values)
            counts["changed"] += 1
        trees[found] = tree if tree.source == "added" else replace(tree, source="edited")
    return Applied(
        trees,
        counts["added"],
        counts["removed"],
        counts["moved"],
        counts["changed"],
        counts["unmatched"],
    )


def measure_at(
    chm: NDArray[np.float64], row: float, col: float, cell_m: float, reach_m: float = 1.5
) -> tuple[float, float]:
    """Height and crown diameter of a tree whose top is near (row, col), read from the canopy.

    The top is the highest cell within ``reach_m``; the crown's edge, in each of 8 directions,
    is where the canopy falls below half the top's height (or 2 m); the diameter is twice the
    median of those radii. A place with no canopy gives (0, 0)."""
    rows, cols = chm.shape
    r0, c0 = int(np.floor(row)), int(np.floor(col))
    k = max(1, round(reach_m / cell_m))
    box = chm[max(0, r0 - k) : r0 + k + 1, max(0, c0 - k) : c0 + k + 1]
    if box.size == 0 or not np.isfinite(box).any():
        return 0.0, 0.0
    flat = int(np.nanargmax(box))
    r, c = max(0, r0 - k) + flat // box.shape[1], max(0, c0 - k) + flat % box.shape[1]
    top = float(chm[r, c])
    if top <= 0:
        return 0.0, 0.0
    edge = max(2.0, EDGE_SHARE * top)
    radii = []
    steps = int(MAX_RADIUS_M / cell_m)
    for angle in np.arange(RAYS) * 2 * np.pi / RAYS:
        dr, dc = -np.sin(angle), np.cos(angle)
        reach = steps
        for s in range(1, steps + 1):
            rr, cc = round(r + dr * s), round(c + dc * s)
            if not (0 <= rr < rows and 0 <= cc < cols) or not chm[rr, cc] >= edge:
                reach = s
                break
        radii.append((reach - 0.5) * cell_m)
    return round(top, 2), round(2 * float(np.median(radii)), 2)
