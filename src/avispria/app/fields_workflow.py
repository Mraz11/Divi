# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fields one by one on a farm (core/fields.py): what each field holds, written as
``analysis/fields.geojson`` and ``analysis/fields.csv``.

The fields are drawn by hand: on the map of the Fields page, like any correction, or given as a
file (a KML, KMZ, GeoJSON or shapefile of the plots, from QGIS, Google Earth or traced from a
mouza map). They are kept with the corrections (``edits/fields.json``, a ``draw`` step each) and
used every time the analysis runs. With or without fields, the whole farm is read as one
(``farm``): its shares of crop, flowering crop, bare soil, water and trees, and the crop height.
"""

from __future__ import annotations

import csv
import io
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from rasterio.transform import Affine
from scipy import ndimage as ndi

from avispria.adapters import safe_write
from avispria.adapters.area_file import AreaFileError
from avispria.app import drawn_areas as D
from avispria.app.map_files import write_outlines
from avispria.core import fields as F

ANALYSIS_DIR = "analysis"
FIELDS = "fields"  # the edit file of the fields drawn by hand
GEOJSON, TABLE, WEAK = "fields.geojson", "fields.csv", "weak_patches.geojson"
COLUMNS = ("id", "area_m2", "state", "green_pct", "flowering_pct", "bare_pct", "water_pct",
           "trees_pct", "crop_height_m", "crop_top_m", "over_water", "weak_pct")  # fmt: skip
WHY = {F.THIN: "thinner", F.LOW: "lower", F.THIN | F.LOW: "thinner and lower"}
NOT_YET = (
    "no fields drawn yet: draw your fields on the map of the Fields page (or give a file of "
    "them there), then apply"
)


class FieldsError(ValueError):
    """The fields could not be found; the message says why."""


def drawn(results: Path) -> D.Rings:
    """The fields drawn by hand: one ring of [longitude, latitude] each."""
    return D.drawn(results, FIELDS)


def keep_drawn(results: Path, source: Path, *, replace: bool = False) -> int:
    """Add the fields drawn in ``source`` to those kept (or put them in their place); returns
    how many were added. Undo takes them back."""
    try:
        return D.keep_drawn(results, FIELDS, source, replace=replace)
    except AreaFileError as exc:
        raise FieldsError(str(exc)) from exc


def forget_drawn(results: Path) -> None:
    D.forget_drawn(results, FIELDS)


def run_fields(results: Path) -> dict[str, Any]:
    """The whole farm, and what each field drawn for ``results`` holds; returns the summary's
    ``fields`` part. Needs the land cover (``analysis/landcover.tif``) and the orthophoto."""
    out = results / ANALYSIS_DIR
    maps = D.read_maps(results)
    if maps is None:
        raise FieldsError("fields need the land cover and the orthophoto: run the analyses first")
    classes, grid, crs, rgb, height = maps.classes, maps.grid, maps.crs, maps.rgb, maps.height
    shape = classes.shape
    whole = F.whole_farm(classes, rgb, height, abs(grid.a))
    farm = {} if whole is None else {k: v for k, v in asdict(whole).items() if k != "id"}
    rings = drawn(results)
    if not rings:
        for name in (GEOJSON, TABLE, WEAK):
            (out / name).unlink(missing_ok=True)
        return {"fields": 0, "note": NOT_YET, "farm": farm}
    labels = D.labels_of(rings, crs, grid, shape)
    fields = F.field_stats(labels, classes, rgb, height, abs(grid.a))
    weak = F.weak_patches(labels, classes, height, abs(grid.a))
    patches = _write_weak(weak, labels, grid, crs, out / WEAK)
    weak_pct = {f.id: weak.pct.get(f.id, 0.0) for f in fields}
    by_id = {f.id: {**asdict(f), "weak_pct": weak_pct[f.id]} for f in fields}
    features = [
        {"type": "Feature", "geometry": D.geometry(ring), "properties": by_id[i]}
        for i, ring in enumerate(rings, start=1)
        if i in by_id
    ]
    safe_write.write_text(
        out / GEOJSON, json.dumps({"type": "FeatureCollection", "features": features})
    )
    table = io.StringIO()
    writer = csv.writer(table, lineterminator="\n")
    writer.writerow(COLUMNS)
    for f in fields:
        row = by_id[f.id]
        writer.writerow(["" if row.get(c) is None else row[c] for c in COLUMNS])
    safe_write.write_text(out / TABLE, table.getvalue())
    states: dict[str, int] = {}
    for f in fields:
        states[f.state] = states.get(f.state, 0) + 1
    return {
        "fields": len(fields),
        "fields_ha": round(sum(f.area_m2 for f in fields) / 10_000, 2),
        "states": states,
        "farm": farm,
        "weak_patches": len(patches),
        "weak_ha": round(sum(p["area_m2"] for p in patches) / 10_000, 2),
        "method": "fields drawn by hand; what each holds from the land cover, states by colour "
        "alone (core/fields.py); crops are not told apart",
    }


def _write_weak(
    weak: F.WeakPatches, labels: np.ndarray, grid: Affine, crs: Any, path: Path
) -> list[dict[str, Any]]:
    """The weak patches as outlines, each with its field, size and why; returns their records."""
    pieces, _ = ndi.label(weak.mask > 0)
    records: dict[int, dict[str, Any]] = {}
    cell2 = abs(grid.a) * abs(grid.e)
    for i, where in enumerate(ndi.find_objects(pieces), start=1):
        if where is None:
            continue
        here = pieces[where] == i
        records[i] = {
            "field": int(np.bincount(labels[where][here]).argmax()),
            "area_m2": round(float(here.sum()) * cell2, 1),
            "why": WHY[int(np.bitwise_or.reduce(weak.mask[where][here]))],
        }
    write_outlines(pieces, records, grid, crs, path)
    return list(records.values())


def fields_or_why(results: Path) -> dict[str, Any]:
    """``run_fields``, or why it could not run (the rest of the analysis goes on)."""
    try:
        return run_fields(results)
    except (FieldsError, AreaFileError, OSError, rasterio.errors.RasterioError) as exc:
        return {"error": str(exc)}
