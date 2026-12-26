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
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.transform import Affine
from rasterio.vrt import WarpedVRT
from scipy import ndimage as ndi

from avispria.adapters import overviews, safe_write
from avispria.adapters.area_file import AreaFileError, read_area_file
from avispria.app.edits import EditFile
from avispria.app.labels_sources import to_map_shape
from avispria.app.map_edits import area
from avispria.app.map_files import write_outlines
from avispria.core import fields as F

ANALYSIS_DIR = "analysis"
FIELDS = "fields"  # the edit file of the fields drawn by hand
GEOJSON, TABLE, WEAK = "fields.geojson", "fields.csv", "weak_patches.geojson"
COLUMNS = ("id", "area_m2", "state", "green_pct", "flowering_pct", "bare_pct", "water_pct",
           "trees_pct", "crop_height_m", "crop_top_m", "weak_pct")  # fmt: skip
WHY = {F.THIN: "thinner", F.LOW: "lower", F.THIN | F.LOW: "thinner and lower"}
NOT_YET = (
    "no fields drawn yet: draw your fields on the map of the Fields page (or give a file of "
    "them there), then apply"
)


class FieldsError(ValueError):
    """The fields could not be found; the message says why."""


def drawn(results: Path) -> list[list[list[float]]]:
    """The fields drawn by hand: one ring of [longitude, latitude] each."""
    return [st["ring"] for st in EditFile(results, FIELDS).steps if st.get("kind") == "draw"]


def keep_drawn(results: Path, source: Path, *, replace: bool = False) -> int:
    """Add the fields drawn in ``source`` to those kept (or put them in their place); returns
    how many were added. Undo takes them back."""
    try:
        polygons = read_area_file(source).polygons
    except AreaFileError as exc:
        raise FieldsError(str(exc)) from exc
    file = EditFile(results, FIELDS)
    new = [area("draw", list(p.exterior.coords)[:-1]) for p in polygons]
    file.change(new if replace else [*file.steps, *new])
    return len(new)


def forget_drawn(results: Path) -> None:
    EditFile(results, FIELDS).reset()


def _read(path: Path, crs: Any, grid: Affine, shape: tuple[int, int], bands: tuple[int, ...],
          resampling: Resampling) -> np.ndarray:  # fmt: skip
    """``bands`` of ``path`` on the grid ``grid``/``shape``. Averaged by GDAL's warper: a
    boundless windowed read samples instead, and the plots' texture then drowns their ridges."""
    overviews.forget(path)
    size = {"width": shape[1], "height": shape[0]}
    with (
        rasterio.open(path) as src,
        WarpedVRT(src, crs=crs, transform=grid, resampling=resampling, **size) as vrt,
    ):
        return np.asarray(vrt.read(bands))


def _geometry(ring: list[list[float]]) -> dict[str, Any]:
    return {"type": "Polygon", "coordinates": [[*ring, ring[0]]]}


def _labels(rings: list[list[list[float]]], crs: Any, grid: Affine, shape: tuple[int, int]
            ) -> np.ndarray:  # fmt: skip
    to_map = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    shapes = [(to_map_shape(_geometry(r), to_map), i) for i, r in enumerate(rings, start=1)]
    if not shapes:
        return np.zeros(shape, np.int32)
    return rasterize(shapes, out_shape=shape, transform=grid, dtype="int32")


def run_fields(results: Path) -> dict[str, Any]:
    """The whole farm, and what each field drawn for ``results`` holds; returns the summary's
    ``fields`` part. Needs the land cover (``analysis/landcover.tif``) and the orthophoto."""
    out = results / ANALYSIS_DIR
    cover, ortho = out / "landcover.tif", results / "odm_orthophoto" / "odm_orthophoto.tif"
    chm = results / "canopy" / "chm.tif"
    if not cover.is_file() or not ortho.is_file():
        raise FieldsError("fields need the land cover and the orthophoto: run the analyses first")
    with rasterio.open(cover) as src:
        classes, grid, crs = src.read(1), src.transform, src.crs
    shape = classes.shape
    rgb = _read(ortho, crs, grid, shape, (1, 2, 3), Resampling.average).transpose(1, 2, 0)
    height = (_read(chm, crs, grid, shape, (1,), Resampling.bilinear)[0].astype(float)
              if chm.is_file() else np.full(shape, np.nan))  # fmt: skip
    whole = F.whole_farm(classes, rgb.astype(float), height, abs(grid.a))
    farm = {} if whole is None else {k: v for k, v in asdict(whole).items() if k != "id"}
    rings = drawn(results)
    if not rings:
        for name in (GEOJSON, TABLE, WEAK):
            (out / name).unlink(missing_ok=True)
        return {"fields": 0, "note": NOT_YET, "farm": farm}
    labels = _labels(rings, crs, grid, shape)
    fields = F.field_stats(labels, classes, rgb.astype(float), height, abs(grid.a))
    weak = F.weak_patches(labels, classes, height, abs(grid.a))
    patches = _write_weak(weak, labels, grid, crs, out / WEAK)
    weak_pct = {f.id: weak.pct.get(f.id, 0.0) for f in fields}
    by_id = {f.id: {**asdict(f), "weak_pct": weak_pct[f.id]} for f in fields}
    features = [
        {"type": "Feature", "geometry": _geometry(ring), "properties": by_id[i]}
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
