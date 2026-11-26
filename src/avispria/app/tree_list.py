# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The trees of the inventory: the automatic crowns with the hand corrections applied, and the
map layer of them (``analysis/trees.geojson``, one point per tree with its values)."""

from __future__ import annotations

import csv
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.transform import Affine

from avispria.adapters import safe_write
from avispria.app.canopy_workflow import CANOPY_DIR
from avispria.app.edits import TREES, EditError, EditFile, lonlat_of, tree_steps
from avispria.core.crowns import CrownReport
from avispria.core.tree_edits import Applied, Tree, apply_steps, measure_at, nearest

LAYER = "analysis/trees.geojson"


def automatic(crowns: CrownReport, grid: Affine) -> list[Tree]:
    """The crowns found automatically (built structures left out), as trees."""
    out = []
    for c in crowns.crowns:
        if c.structure:
            continue
        x, y = grid * (c.col + 0.5, c.row + 0.5)
        out.append(Tree(c.id, float(x), float(y), c.height_m, c.diameter_m, crown_id=c.id))
    return out


def corrected(
    results_dir: Path, crowns: CrownReport, chm: np.ndarray, grid: Affine, crs: object
) -> Applied:
    """The inventory's trees: automatic, then the steps in ``results/edits/trees.json``."""
    auto = automatic(crowns, grid)
    try:
        raw = EditFile(results_dir, TREES).steps
    except EditError as exc:
        raise ValueError(str(exc)) from exc
    if not raw:
        return Applied(auto)
    inverse, cell = ~grid, abs(grid.a)

    def measure(x: float, y: float) -> tuple[float, float]:
        col, row = inverse * (x, y)
        return measure_at(chm, row, col, cell)

    return apply_steps(auto, tree_steps(raw, crs), measure)


def write_layer(
    results_dir: Path, trees: Sequence[Tree], crs: object, biomass_kg: Sequence[float | None]
) -> Path:
    """One point per tree, with what the tree editor shows."""
    lonlat = lonlat_of(crs)
    features = []
    for t, agb in zip(trees, biomass_kg, strict=True):
        lon, lat = lonlat(t.x, t.y)
        props = {
            "id": t.id,
            "source": t.source,
            "height_m": round(t.height_m, 2),
            "diameter_m": round(t.diameter_m, 2),
            "dbh_cm": t.dbh_cm,
            "species": t.species,
            "notes": t.notes,
            "height_measured": t.height_measured,
            "agb_kg": agb,
        }
        point = {"type": "Point", "coordinates": [round(lon, 8), round(lat, 8)]}
        features.append({"type": "Feature", "geometry": point, "properties": props})
    path = results_dir / LAYER
    safe_write.write_text(path, json.dumps({"type": "FeatureCollection", "features": features}))
    return path


@dataclass(frozen=True)
class Preview:
    """The trees as the corrections make them, before the analysis runs again (for the map)."""

    trees: list[dict[str, object]]  # id, lon, lat, height_m, diameter_m, source, values
    applied: Applied
    steps: int


_CHM: dict[tuple[str, int], tuple[np.ndarray, Affine, object]] = {}


def _chm(results_dir: Path) -> tuple[np.ndarray, Affine, object]:
    path = results_dir / CANOPY_DIR / "chm.tif"
    key = (str(path), path.stat().st_mtime_ns)
    if key not in _CHM:
        _CHM.clear()
        with rasterio.open(path) as src:
            _CHM[key] = (src.read(1).astype(float), src.transform, src.crs)
    return _CHM[key]


def preview(results_dir: Path) -> Preview:
    """The automatic trees (``canopy/crowns.csv``) with the saved corrections applied, measured
    on ``canopy/chm.tif`` as the analysis does; raises ValueError without them."""
    try:
        chm, grid, crs = _chm(results_dir)
        with (results_dir / CANOPY_DIR / "crowns.csv").open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    except (OSError, rasterio.errors.RasterioError) as exc:
        raise ValueError("the trees are not made yet: run the analyses first") from exc
    to_map = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    auto = []
    for row in rows:
        if row.get("structure") == "True":
            continue
        x, y = to_map.transform(float(row["lon"]), float(row["lat"]))
        tree_id = int(row["id"])
        auto.append(
            Tree(tree_id, x, y, float(row["height_m"]), float(row["diameter_m"]), crown_id=tree_id)
        )
    raw = EditFile(results_dir, TREES).steps
    inverse, cell = ~grid, abs(grid.a)

    def measure(x: float, y: float) -> tuple[float, float]:
        col, row_ = inverse * (x, y)
        return measure_at(chm, row_, col, cell)

    applied = apply_steps(auto, tree_steps(raw, crs), measure) if raw else Applied(auto)
    lonlat = lonlat_of(crs)
    shown = []
    for t in applied.trees:
        lon, lat = lonlat(t.x, t.y)
        shown.append(
            {
                "id": t.id,
                "lon": lon,
                "lat": lat,
                "height_m": round(t.height_m, 1),
                "diameter_m": round(t.diameter_m, 1),
                "source": t.source,
                "dbh_cm": t.dbh_cm,
                "species": t.species,
                "notes": t.notes,
                "height_measured": t.height_measured,
            }
        )
    return Preview(shown, applied, len(raw))


def verdicts(results_dir: Path, trees: Sequence[Tree], crs: object) -> dict[int, str]:
    """The symptom checks entered by hand (``results/edits/symptoms.json``), by tree id: each
    goes to the tree at its place (the last check of a tree counts)."""
    try:
        raw = EditFile(results_dir, "symptoms").steps
    except EditError as exc:
        raise ValueError(str(exc)) from exc
    to_map = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    found: dict[int, str] = {}
    for step in raw:
        if step.get("kind") != "verdict":
            continue
        x, y = to_map.transform(float(step["lon"]), float(step["lat"]))
        k = nearest(trees, x, y)
        if k is not None:
            found[trees[k].id] = str(step["verdict"])
    return found
