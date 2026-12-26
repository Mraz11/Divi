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
import math
from dataclasses import asdict, replace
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
from avispria.app.reference_surface import read_reference
from avispria.core import crop_height as H
from avispria.core import fields as F

ANALYSIS_DIR = "analysis"
FIELDS = "fields"  # the edit file of the fields drawn by hand
GEOJSON, TABLE, WEAK = "fields.geojson", "fields.csv", "weak_patches.geojson"
COLUMNS = ("id", "area_m2", "state", "green_pct", "flowering_pct", "bare_pct", "water_pct",
           "trees_pct", "crop_height_m", "crop_top_m", "height_from", "over_water",
           "weak_pct")  # fmt: skip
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
    classes, grid, crs, rgb = maps.classes, maps.grid, maps.crs, maps.rgb
    shape, cell = classes.shape, abs(grid.a)
    rings = drawn(results)
    labels = D.labels_of(rings, crs, grid, shape)
    ref, alignment = _bare_soil(results, maps, labels)
    farm = _whole(maps, ref, alignment)
    used = {"reference": None if alignment is None else _clean(asdict(alignment))}
    if not rings:
        for name in (GEOJSON, TABLE, WEAK):
            (out / name).unlink(missing_ok=True)
        return {"fields": 0, "note": NOT_YET, "farm": farm, "crop_height_from": used}
    height, source = maps.height, {}
    if maps.dsm is not None:
        height, source = H.crop_heights(labels, classes, maps.dsm, maps.height, ref, alignment)
    fields = [
        replace(f, height_from=source.get(f.id, H.FROM_GROUND))
        for f in F.field_stats(labels, classes, rgb, height, cell)
    ]
    froms: dict[str, int] = {}
    for f in fields:
        froms[f.height_from] = froms.get(f.height_from, 0) + 1
    weak = F.weak_patches(labels, classes, height, cell)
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
        "crop_height_from": {"fields": froms, **used},
        "weak_patches": len(patches),
        "weak_ha": round(sum(p["area_m2"] for p in patches) / 10_000, 2),
        "method": "fields drawn by hand; what each holds from the land cover, states by colour "
        "alone (core/fields.py); crops are not told apart",
    }


def _clean(record: dict[str, Any]) -> dict[str, Any]:
    return {k: None if isinstance(v, float) and math.isnan(v) else v for k, v in record.items()}


def _bare_soil(
    results: Path, maps: D.Maps, labels: np.ndarray
) -> tuple[np.ndarray | None, H.Alignment | None]:
    """The bare-soil surface kept for these maps, lined up on this flight (None without one)."""
    if maps.dsm is None:
        return None, None
    try:
        ref = read_reference(results, maps.crs, maps.grid, maps.classes.shape)
    except FileNotFoundError:
        return None, None
    return ref, H.align(maps.dsm, ref, maps.classes, labels)


def _whole(maps: D.Maps, ref: np.ndarray | None, alignment: H.Alignment | None) -> dict[str, Any]:
    """The whole farm read as one field, measured from the bare soil when there is one."""
    height, source = maps.height, H.FROM_GROUND
    if ref is not None and maps.dsm is not None:
        everywhere = (maps.classes != 0).astype(np.int32)
        height, _ = H.crop_heights(
            everywhere, maps.classes, maps.dsm, maps.height, ref, alignment, water=False
        )
        source = H.FROM_BARE_SOIL
    whole = F.whole_farm(maps.classes, maps.rgb, height, abs(maps.grid.a))
    if whole is None:
        return {}
    return {k: v for k, v in asdict(replace(whole, height_from=source)).items() if k != "id"}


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


def save_fields(results: Path) -> dict[str, Any]:
    """``run_fields``, and its part of the analysis summary brought up to date."""
    found = run_fields(results)
    summary_path = results / ANALYSIS_DIR / "surface_summary.json"
    if summary_path.is_file():
        summary = json.loads(summary_path.read_text("utf-8"))
        summary["fields"] = found
        safe_write.write_text(summary_path, json.dumps(summary, indent=2))
    return found


def fields_or_why(results: Path) -> dict[str, Any]:
    """``run_fields``, or why it could not run (the rest of the analysis goes on)."""
    try:
        return run_fields(results)
    except (FieldsError, AreaFileError, OSError, rasterio.errors.RasterioError) as exc:
        return {"error": str(exc)}
