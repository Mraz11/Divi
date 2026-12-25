# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The blocks a person checks in full, kept with the maps (``edits/checked_areas.geojson``).

Given once (a KML, KMZ, shapefile or GeoJSON, drawn in QGIS by the reference-area protocol),
they are shown on the editor maps while checking, and the export of training data (test
tiles) and the score of the automatic analysis use them when no other file is given. Each
polygon stays a block of its own, numbered in the file's order, even where blocks touch."""

from __future__ import annotations

import json
from pathlib import Path

from shapely.geometry import mapping

from avispria.adapters.area_file import read_area_file
from avispria.adapters.safe_write import saving

CHECKED = "edits/checked_areas.geojson"  # under the results folder, in longitude/latitude


def keep_checked(results: Path, source: Path) -> int:
    """Keep the blocks of ``source`` with the maps; returns how many. A file that cannot be
    read, or holds no areas, raises ``AreaFileError`` and keeps nothing."""
    found = read_area_file(source)
    features = [
        {"type": "Feature", "properties": {"block": k}, "geometry": mapping(polygon)}
        for k, polygon in enumerate(found.polygons, start=1)
    ]
    path = results / CHECKED
    path.parent.mkdir(parents=True, exist_ok=True)
    with saving(path) as part:
        part.write_text(
            json.dumps({"type": "FeatureCollection", "features": features}), encoding="utf-8"
        )
    return len(features)


def checked_file(results: Path) -> Path | None:
    """The kept blocks, if any."""
    path = results / CHECKED
    return path if path.is_file() else None


def forget_checked(results: Path) -> None:
    (results / CHECKED).unlink(missing_ok=True)
