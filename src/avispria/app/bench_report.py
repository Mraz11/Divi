# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What ``divi bench`` writes: ``bench.md`` (the table, inside the point cloud step, the changes
kept and the engine options to use) and ``bench.csv`` (the same numbers, one row per run)."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from pathlib import Path

from avispria.adapters import safe_write
from avispria.core.bench import (
    CAMERAS,
    CLOUD,
    Change,
    Measure,
    Verdict,
    as_arguments,
    cloud_table,
    options_of,
    table,
)


def csv_text(rows: list[tuple[str, Measure, Verdict | None]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")  # the file write adds "\r" on Windows
    writer.writerow(
        ["run", "kept", "minutes", "saved_pct", "cameras_min", "point_cloud_min",
         "photos_placed_pct", "reprojection_px", "canopy_cover_pct", "trees", "tree_height_m",
         "orthophoto_ha", "problems"]
    )  # fmt: skip
    for name, m, v in rows:
        writer.writerow(
            [
                name,
                "reference" if v is None else v.kept,
                round(m.seconds / 60, 1),
                "" if v is None else v.saved_pct,
                _minutes(m, CAMERAS),
                _minutes(m, CLOUD),
                "" if m.placed_pct is None else round(m.placed_pct, 2),
                m.reprojection_px,
                m.canopy_cover_pct,
                m.trees,
                m.tree_height_m,
                "" if m.ortho_m2 is None else round(m.ortho_m2 / 1e4, 3),
                "" if v is None else "; ".join(v.problems),
            ]
        )
    return out.getvalue()


def _minutes(m: Measure, step: str) -> float | str:
    return round(m.steps[step] / 60, 1) if step in m.steps else ""


@dataclass(frozen=True)
class Choice:
    given: list[Change]  # taken as part of the reference
    kept: list[Change]  # kept by the bench
    note: str = ""  # why fewer were kept than passed alone


def write_report(
    out: Path, preset: str, photos: int, rows: list[tuple[str, Measure, Verdict | None]],
    choice: Choice, last: Measure,
) -> Path:  # fmt: skip
    ref = rows[0][1]
    given = f" with {', '.join(c.title for c in choice.given)}" if choice.given else ""
    text = [
        "# Dīvi bench: faster maps on this computer",
        "",
        f"{photos} photos from the middle of the flight. Reference: preset `{preset}`{given}. "
        "Each change is tried on its own on top of the reference, and kept when it saves at "
        "least 10% of the reference's time and every measure stays within the reference's "
        "limits (photos placed -1 point, reprojection error +10%, canopy cover ±1 point, trees "
        "±3%, median tree height ±0.3 m, orthophoto area -1%). The changes kept are then tried "
        "together, held to the same limits. Cameras and point cloud: the engine's two longest "
        "steps.",
        "",
        table(rows),
    ]
    inside = cloud_table(rows)
    if inside:
        text += ["Inside the point cloud step:", "", inside]
    if choice.note:
        text += [choice.note, ""]
    options = options_of([*choice.given, *choice.kept])
    if choice.kept:
        saved = (ref.seconds - last.seconds) / ref.seconds * 100 if ref.seconds else 0.0
        text += [
            f"**Kept:** {', '.join(c.title for c in choice.kept)}: "
            f"{last.seconds / 60:.0f} min instead of {ref.seconds / 60:.0f} ({saved:.0f}% less).",
            "",
        ]
    else:
        text += ["**Nothing kept:** no change saved enough time within the limits.", ""]
    if options:
        text.append(f"Engine options: `{as_arguments(options)}`")
    path = out / "bench.md"
    safe_write.write_text(path, "\n".join(text).rstrip() + "\n")
    safe_write.write_text(out / "bench.csv", csv_text(rows))
    return path
