# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fields one by one on a farm (core/fields.py): what each field holds, written as
``analysis/fields.geojson`` and ``analysis/fields.csv``.

The fields are drawn by hand (a KML, KMZ, GeoJSON or shapefile of the plots, from QGIS, Google
Earth or traced from a mouza map) and given once: they are kept with the corrections, in
``edits/fields.geojson``, and used every time the analysis runs.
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
import shapely.geometry
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.transform import Affine
from rasterio.vrt import WarpedVRT

from avispria.adapters import overviews, safe_write
from avispria.adapters.area_file import AreaFileError, read_area_file
from avispria.app.edits import EDITS_DIR
from avispria.app.labels_sources import to_map_shape
from avispria.core import fields as F

ANALYSIS_DIR = "analysis"
DRAWN = "fields.geojson"  # in edits/: the fields drawn by hand
GEOJSON, TABLE = "fields.geojson", "fields.csv"
COLUMNS = ("id", "area_m2", "state", "green_pct", "flowering_pct", "bare_pct", "water_pct",
           "trees_pct", "crop_height_m")  # fmt: skip
NOT_YET = (
    "no fields drawn yet: draw the plots (QGIS, Google Earth, a mouza map) and give them once "
    "with `divi fields <maps> --drawn fields.kml`"
)


class FieldsError(ValueError):
    """The fields could not be found; the message says why."""


def drawn_path(results: Path) -> Path:
    return results / EDITS_DIR / DRAWN


def keep_drawn(results: Path, source: Path) -> int:
    """Keep the fields drawn in ``source`` with the corrections; returns how many."""
    try:
        polygons = read_area_file(source).polygons
    except AreaFileError as exc:
        raise FieldsError(str(exc)) from exc
    if not polygons:
        raise FieldsError(f"{source.name} holds no field outlines (polygons)")
    features = [
        {"type": "Feature", "properties": {"id": i}, "geometry": shapely.geometry.mapping(p)}
        for i, p in enumerate(polygons, start=1)
    ]
    path = drawn_path(results)
    path.parent.mkdir(parents=True, exist_ok=True)
    safe_write.write_text(path, json.dumps({"type": "FeatureCollection", "features": features}))
    return len(features)


def forget_drawn(results: Path) -> None:
    drawn_path(results).unlink(missing_ok=True)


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


def _drawn_labels(results: Path, crs: Any, grid: Affine, shape: tuple[int, int]) -> np.ndarray:
    data = json.loads(drawn_path(results).read_text("utf-8"))
    to_map = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    shapes = [
        (to_map_shape(f["geometry"], to_map), i)
        for i, f in enumerate(data.get("features", []), start=1)
    ]
    if not shapes:
        return np.zeros(shape, np.int32)
    return rasterize(shapes, out_shape=shape, transform=grid, dtype="int32")


def run_fields(results: Path) -> dict[str, Any]:
    """What each field drawn for ``results`` holds; returns the summary's ``fields`` part.
    Needs the land cover (``analysis/landcover.tif``) and the orthophoto."""
    if not drawn_path(results).is_file():
        return {"fields": 0, "note": NOT_YET}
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
    drawn = json.loads(drawn_path(results).read_text("utf-8")).get("features", [])
    labels = _drawn_labels(results, crs, grid, shape)
    fields = F.field_stats(labels, classes, rgb.astype(float), height, abs(grid.a))
    by_id = {f.id: f for f in fields}
    features = [
        {"type": "Feature", "geometry": feature["geometry"], "properties": asdict(by_id[i])}
        for i, feature in enumerate(drawn, start=1)
        if i in by_id
    ]
    safe_write.write_text(
        out / GEOJSON, json.dumps({"type": "FeatureCollection", "features": features})
    )
    table = io.StringIO()
    writer = csv.writer(table, lineterminator="\n")
    writer.writerow(COLUMNS)
    for f in fields:
        writer.writerow(["" if getattr(f, c) is None else getattr(f, c) for c in COLUMNS])
    safe_write.write_text(out / TABLE, table.getvalue())
    states: dict[str, int] = {}
    for f in fields:
        states[f.state] = states.get(f.state, 0) + 1
    return {
        "fields": len(fields),
        "fields_ha": round(sum(f.area_m2 for f in fields) / 10_000, 2),
        "states": states,
        "method": "fields drawn by hand; what each holds from the land cover, states by colour "
        "alone (core/fields.py); crops are not told apart",
    }


def fields_or_why(results: Path) -> dict[str, Any]:
    """``run_fields``, or why it could not run (the rest of the analysis goes on)."""
    try:
        return run_fields(results)
    except (FieldsError, AreaFileError, OSError, rasterio.errors.RasterioError) as exc:
        return {"error": str(exc)}
