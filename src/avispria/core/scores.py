# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How well Dīvi's automatic analysis agrees with what a person checked by hand: the scores
BrODi, Dīvi's own model, must beat (pure logic; app/labels_score.py reads the maps).

* **Tree tops.** A top found is right when a checked tree's top is within 1.5 m: the closest
  pairs are taken first, each top only once. Precision is the share of the tops found that are
  trees, recall the share of the trees that were found, F1 their harmonic mean.
* **Crowns.** A crown found is right when it and a crown drawn by hand overlap by at least half
  of their joint area (IoU 0.5, as in the COCO and NeonTreeEvaluation benchmarks).
* **Areas**, cell by cell: per class the IoU (cells right / cells either side called this
  class), the user's accuracy (of the cells the analysis called this class, the share that is)
  and the producer's accuracy (of the cells of this class, the share it found); the overall
  accuracy and the mean IoU of the classes checked. Cells a person left unsaid are not scored;
  cells the analysis left unsaid count as wrong.

Only what lies inside the checked areas counts: a tree inside found by a top just outside is
found; a top inside paired with a tree just outside is neither right nor wrong.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.spatial import cKDTree
from shapely.strtree import STRtree

MATCH_M = 1.5  # a top found this close to a checked tree's top is that tree
MIN_IOU = 0.5  # a crown found overlapping a drawn one this much is that crown
Pair = tuple[int, int, float]  # checked, found, distance or IoU


def _share(part: float, whole: float) -> float | None:
    return part / whole if whole else None


def _round(value: float | None, digits: int = 3) -> float | None:
    return None if value is None else round(value, digits)


@dataclass(frozen=True)
class Count:
    tp: int  # found and right
    fp: int  # found, but not there
    fn: int  # there, but not found

    @property
    def precision(self) -> float | None:
        return _share(self.tp, self.tp + self.fp)

    @property
    def recall(self) -> float | None:
        return _share(self.tp, self.tp + self.fn)

    @property
    def f1(self) -> float | None:
        p, r = self.precision, self.recall
        return None if p is None or r is None or p + r == 0 else 2 * p * r / (p + r)

    def record(self) -> dict[str, Any]:
        return {
            "tp": self.tp,
            "fp": self.fp,
            "fn": self.fn,
            "precision": _round(self.precision),
            "recall": _round(self.recall),
            "f1": _round(self.f1),
        }


def _greedy(candidates: list[Pair], best_first: bool) -> list[Pair]:
    taken_t: set[int] = set()
    taken_f: set[int] = set()
    out = []
    for i, j, v in sorted(candidates, key=lambda c: ((-c[2] if best_first else c[2]), c[0], c[1])):
        if i not in taken_t and j not in taken_f:
            taken_t.add(i)
            taken_f.add(j)
            out.append((i, j, v))
    return out


def match_points(
    truth: NDArray[np.float64], found: NDArray[np.float64], max_m: float
) -> list[Pair]:
    """Checked and found tops paired, closest first, each once, no farther than ``max_m``."""
    if len(truth) == 0 or len(found) == 0:
        return []
    near = cKDTree(truth).sparse_distance_matrix(cKDTree(found), max_m, output_type="ndarray")
    return _greedy([(int(i), int(j), float(v)) for i, j, v in near], best_first=False)


def _count(
    pairs: list[Pair], truth_in: NDArray[np.bool_], found_in: NDArray[np.bool_]
) -> tuple[Count, list[Pair]]:
    counted = [p for p in pairs if truth_in[p[0]]]
    paired_t, paired_f = {p[0] for p in pairs}, {p[1] for p in pairs}
    fn = sum(1 for i in np.flatnonzero(truth_in) if int(i) not in paired_t)
    fp = sum(1 for j in np.flatnonzero(found_in) if int(j) not in paired_f)
    return Count(len(counted), fp, fn), counted


def count_points(
    truth: NDArray[np.float64],
    truth_in: NDArray[np.bool_],
    found: NDArray[np.float64],
    found_in: NDArray[np.bool_],
    max_m: float = MATCH_M,
) -> tuple[Count, list[tuple[int, int]]]:
    """Right, wrong and missed tops inside the checked areas (``*_in``), and the pairs counted."""
    count, counted = _count(match_points(truth, found, max_m), truth_in, found_in)
    return count, [(i, j) for i, j, _ in counted]


def match_outlines(truth: Sequence[Any], found: Sequence[Any], min_iou: float) -> list[Pair]:
    """Drawn and found outlines paired, the largest overlap (IoU) first, each once."""
    if not truth or not found:
        return []
    index = STRtree(list(found))
    candidates = []
    for i, shape in enumerate(truth):
        for j in index.query(shape, predicate="intersects"):
            other = found[int(j)]
            union = shape.union(other).area
            iou = shape.intersection(other).area / union if union else 0.0
            if iou >= min_iou:
                candidates.append((i, int(j), iou))
    return _greedy(candidates, best_first=True)


def count_outlines(
    truth: Sequence[Any],
    truth_in: NDArray[np.bool_],
    found: Sequence[Any],
    found_in: NDArray[np.bool_],
    min_iou: float = MIN_IOU,
) -> tuple[Count, list[float]]:
    """Right, wrong and missed crowns inside the checked areas, and the IoU of each right one."""
    count, counted = _count(match_outlines(truth, found, min_iou), truth_in, found_in)
    return count, [v for _, _, v in counted]


def confusion(truth: NDArray[np.integer], found: NDArray[np.integer], n: int) -> NDArray[np.int64]:
    """Cells by (checked class, found class) for classes 1..``n``; row 0 (nothing said by the
    person) is left empty, column 0 holds the cells the analysis said nothing of."""
    t, f = truth.ravel().astype(np.int64), found.ravel().astype(np.int64)
    keep = (t > 0) & (t <= n)
    f = np.where((f >= 0) & (f <= n), f, 0)
    counts = np.bincount(t[keep] * (n + 1) + f[keep], minlength=(n + 1) ** 2)
    return counts.reshape(n + 1, n + 1)


def area_scores(
    matrix: NDArray[np.int64], names: Mapping[int, str], cell_m2: float
) -> dict[str, Any] | None:
    """Per class IoU, user's and producer's accuracy and areas; overall accuracy; mean IoU."""
    cells = int(matrix[1:].sum())
    if cells == 0:
        return None
    classes, ious = {}, []
    for code, name in names.items():
        right, truth, found = (
            int(matrix[code, code]),
            int(matrix[code].sum()),
            int(matrix[1:, code].sum()),
        )
        if truth == 0 and found == 0:
            continue
        iou = right / (truth + found - right)
        if truth:
            ious.append(iou)
        classes[name] = {
            "iou": _round(iou),
            "users": _round(_share(right, found)),
            "producers": _round(_share(right, truth)),
            "truth_m2": round(truth * cell_m2, 1),
            "found_m2": round(found * cell_m2, 1),
        }
    return {
        "overall": _round(float(np.trace(matrix[1:, 1:])) / cells),
        "mean_iou": _round(sum(ious) / len(ious)) if ious else None,
        "cells": cells,
        "checked_m2": round(cells * cell_m2, 1),
        "classes": classes,
    }


def _num(value: Any) -> str:
    return "-" if value is None else f"{value:.3f}"


def as_markdown(record: Mapping[str, Any]) -> str:
    """The scores as Markdown tables, for a report or a paper."""
    lines = [f"Checked by hand: {record.get('reference_ha', 0):g} ha", ""]
    rows = []
    trees, crowns = record.get("trees"), record.get("crowns")
    if trees:
        rows.append((f"Tree tops (within {trees['match_m']:g} m)", trees))
    if crowns:
        rows.append((f"Crowns (IoU {crowns['min_iou']:g})", crowns))
    if rows:
        lines += [
            "| | Right | Wrong | Missed | Precision | Recall | F1 |",
            "|---|---|---|---|---|---|---|",
        ]
        lines += [
            f"| {name} | {c['tp']} | {c['fp']} | {c['fn']} | {_num(c['precision'])} | "
            f"{_num(c['recall'])} | {_num(c['f1'])} |"
            for name, c in rows
        ]
        lines.append("")
    if trees and trees.get("heights"):
        h = trees["heights"]
        lines += [
            f"Heights of {h['n']} trees measured in the field: mean error {h['mae_m']:.2f} m, "
            f"bias {h['bias_m']:+.2f} m (Dīvi minus the field)",
            "",
        ]
    if not trees:
        lines += ["Tree tops: not scored", ""]
    if not crowns:
        lines += ["Crowns: not scored (no crowns drawn by hand)", ""]
    areas = record.get("areas")
    if areas:
        lines += [
            f"Areas: overall accuracy {_num(areas['overall'])}, mean IoU "
            f"{_num(areas['mean_iou'])} over {areas['checked_m2']:g} m²",
            "",
            "| Class | IoU | User's | Producer's | Checked m² |",
            "|---|---|---|---|---|",
        ]
        lines += [
            f"| {name} | {_num(c['iou'])} | {_num(c['users'])} | {_num(c['producers'])} | "
            f"{c['truth_m2']:.1f} |"
            for name, c in areas["classes"].items()
        ]
    else:
        lines.append("Areas: not scored")
    return "\n".join(lines) + "\n"
