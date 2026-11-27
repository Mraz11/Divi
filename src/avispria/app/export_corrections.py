# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The corrections made by hand, in the export: three GeoPackage layers (points, lines, areas:
one feature per correction, with what it corrected and its values) and lines for README.txt."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import shapely
from pyproj import CRS, Transformer

from avispria.adapters.gpkg import Layer
from avispria.app import corrections
from avispria.core.qml import vector

KINDS = (  # GeoJSON geometry -> layer name, GeoPackage type, style
    ("Point", "corrections_points", "POINT", vector("point", "#ff6f00", "#ffffff", 2.0, "kind")),
    ("LineString", "corrections_lines", "LINESTRING", vector("line", "", "#ff6f00", 0.6)),
    ("Polygon", "corrections_areas", "POLYGON", vector("polygon", "", "#ff6f00", 0.6, "kind")),
)


def layers(results: Path, crs: CRS) -> list[Layer]:
    """The corrections in the map's coordinates, one layer per kind of geometry."""
    move = Transformer.from_crs("EPSG:4326", crs, always_xy=True)

    def to_map(xy: Any) -> Any:
        return np.column_stack(move.transform(xy[:, 0], xy[:, 1]))

    features = corrections.layer(results)["features"]
    out = []
    for geometry, name, kind, style in KINDS:
        mine = [f for f in features if f["geometry"]["type"] == geometry]
        if mine:
            shapes = [
                shapely.transform(shapely.geometry.shape(f["geometry"]), to_map) for f in mine
            ]
            rows = [dict(f["properties"]) for f in mine]
            out.append(Layer(name, kind, shapes, rows, "corrections made by hand in Dīvi", style))
    return out


def notes(results: Path) -> list[str]:
    """README lines naming what was corrected (none without corrections)."""
    found = corrections.lines_of(results)
    if not found:
        return []
    return [
        "",
        "Corrected by hand before this export (the corrections_* layers of the .gpkg show where):",
        *[f"  {line}" for line in found],
    ]
