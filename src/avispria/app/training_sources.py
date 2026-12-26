# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The sources of a training set, checked for commercial use (core/data_licences.py).

Given a CSV of sources (``source, licence, items, credit``; OAM-TCD's parts by their Hugging
Face names, e.g. ``restor/tcd``) or a folder holding Dīvi label exports (``brodi_labels``,
each tile with its licence since 0097), or both in one call."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from avispria.core import labels as L
from avispria.core.data_licences import Source, Verdict, attribution, judge

COLUMNS = {
    "name": ("source", "name", "dataset"),
    "licence": ("licence", "license"),
    "items": ("items", "count", "tiles", "images"),
    "credit": ("credit", "attribution", "citation"),
}


class SourcesError(ValueError):
    """The sources could not be read; the message says why."""


def _from_csv(path: Path) -> list[Source]:
    rows = list(csv.DictReader(io.StringIO(path.read_text("utf-8-sig"))))
    if not rows:
        raise SourcesError(f"{path.name} lists no sources")
    keys = {k.strip().lower(): k for k in rows[0]}

    def pick(row: dict[str, str], what: str) -> str:
        key = next((keys[n] for n in COLUMNS[what] if n in keys), None)
        return (row.get(key) or "").strip() if key else ""

    if not any(n in keys for n in COLUMNS["name"]):
        raise SourcesError(f"{path.name} has no source column (source, name or dataset)")
    out = []
    for row in rows:
        items = pick(row, "items")
        out.append(Source(pick(row, "name"), pick(row, "licence"),
                          int(items) if items.isdigit() else 0, pick(row, "credit")))  # fmt: skip
    return out


def _from_exports(folder: Path) -> list[Source]:
    """One source per licence in each Dīvi label export found under ``folder``."""
    out = []
    for first in sorted({p.parent for s in L.SPLITS for p in folder.rglob(f"{s}.json")}):
        counts: dict[str, int] = {}
        for split in L.SPLITS:
            path = first / f"{split}.json"
            if not path.is_file():
                continue
            for image in json.loads(path.read_text("utf-8")).get("images", []):
                licence = str((image.get("divi") or {}).get("licence", "unknown"))
                counts[licence] = counts.get(licence, 0) + 1
        name = f"{first.parent.name or first.name} (Dīvi tiles)"
        out += [Source(name, licence, n) for licence, n in sorted(counts.items())]
    return out


def read_sources(path: Path) -> list[Source]:
    if path.is_file():
        return _from_csv(path)
    found = _from_exports(path)
    if not found:
        raise SourcesError(f"no Dīvi label exports (train.json, val.json, test.json) in {path}")
    return found


def check_sources(paths: list[Path], credits: Path | None = None) -> list[Verdict]:
    verdicts = judge([s for p in paths for s in read_sources(p)])
    if credits is not None:
        credits.write_text(attribution(verdicts), "utf-8")
    return verdicts
