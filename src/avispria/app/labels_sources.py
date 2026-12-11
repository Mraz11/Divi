# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What BrODi's training labels are made from: Dīvi's own results, with the corrections made in
its editors (trees added, moved or given values by hand), read into map coordinates."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import shapely
from pyproj import Transformer
from shapely.geometry import Point, shape
from shapely.strtree import STRtree

CHM_GSD_M = 0.5  # Dīvi's canopy height model and crowns are made on this grid
DEFAULT_CROWN_M = 3.0  # a tree added by hand with no crown size: a 3 m circle around its top
VALUES = {  # label value: property of analysis/trees.geojson
    "height_m": "height_m",
    "height_measured": "height_measured",
    "crown_diameter_m": "diameter_m",
    "dbh_cm": "dbh_cm",
    "species": "species",
}


@dataclass
class Outline:
    category: str
    shape: Any  # shapely geometry in map coordinates
    source: str
    values: dict[str, Any] = field(default_factory=dict)
    top: tuple[float, float] | None = None


def results_of(folder: Path) -> Path:
    """The results folder of a maps folder (or the folder itself if it is one)."""
    return folder / "results" if (folder / "results").is_dir() else folder


def features(path: Path) -> list[dict[str, Any]]:
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    items = found.get("features") if isinstance(found, dict) else None
    return [f for f in items or [] if isinstance(f, dict) and f.get("geometry")]


def to_map_shape(geometry: dict[str, Any], to_map: Transformer) -> Any:
    def move(coords: np.ndarray) -> np.ndarray:
        xs, ys = to_map.transform(coords[:, 0], coords[:, 1])
        return np.column_stack([xs, ys])

    return shapely.transform(shape(geometry), move)


def _circle(x: float, y: float, diameter_m: float | None) -> Any:
    return Point(x, y).buffer(max(diameter_m or DEFAULT_CROWN_M, 0.5) / 2, quad_segs=4)


def trees(results: Path, to_map: Transformer) -> list[Outline]:
    """Each tree: its crown (from the canopy analysis, or a circle of its crown size for a tree
    a person added) and its top; corrected trees when the inventory ran, else the crowns."""
    crowns = [  # outlines of 50 cm cells: their steps smoothed away
        (to_map_shape(f["geometry"], to_map).simplify(CHM_GSD_M / 2), f.get("properties") or {})
        for f in features(results / "canopy" / "crowns.geojson")
    ]
    tops = features(results / "analysis" / "trees.geojson")
    if not tops:  # no inventory: the crowns as they are, their tops from their own values
        return [
            Outline(
                "tree",
                s,
                "rule",
                {"height_m": p.get("height_m")},
                to_map.transform(p["lon"], p["lat"]) if "lon" in p else None,
            )
            for s, p in crowns
        ]
    tree_index = STRtree([s for s, _ in crowns]) if crowns else None
    taken: set[int] = set()
    found = []
    for feature in tops:
        p = feature.get("properties") or {}
        x, y = to_map.transform(*feature["geometry"]["coordinates"][:2])
        source = "rule" if p.get("source", "auto") == "auto" else "hand"
        outline = None
        if tree_index is not None and p.get("source") != "added":  # added: no crown of its own
            for k in tree_index.query(Point(x, y), predicate="within"):
                if int(k) not in taken:
                    taken.add(int(k))
                    outline = crowns[int(k)][0]
                    break
        values = {
            name: p.get(k)  # trees.geojson as tree_list.write_layer writes it
            for name, k in VALUES.items()
            if p.get(k) not in (None, "")
        }
        if outline is None:
            outline = _circle(x, y, p.get("diameter_m"))
            values["outline"] = "estimated"
        found.append(Outline("tree", outline, source, values, (x, y)))
    return found


def buildings(results: Path, to_map: Transformer) -> list[Outline]:
    found = []
    for feature in features(results / "analysis" / "buildings.geojson"):
        p = feature.get("properties") or {}
        values = {k: p[k] for k in ("height_m", "floors", "roof") if p.get(k) is not None}
        found.append(Outline("building", to_map_shape(feature["geometry"], to_map), "rule", values))
    return found
