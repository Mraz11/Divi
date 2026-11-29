# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The numbers under each map of the report, from its file at full resolution.

* a height, index or rank map: area with data, minimum, percentiles, mean, standard deviation,
  maximum (core/map_stats.py); canopy height also by height band;
* land cover: the area of every class;
* the orthophoto: its size, cell size and the area the photos cover;
* outlines (buildings, roads, water, bare land, crowns): how many, their total and typical area,
  and what each kind has (heights, widths, lengths, kinds), areas measured in the map's own
  coordinates.

Reading a big surface model takes a while, so the numbers are kept in
``analysis/map_stats.json`` with the size and time of the file they came from, and worked out
again only when it changes.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
import shapely
from pyproj import CRS, Transformer
from rasterio.enums import Resampling

from avispria.adapters import safe_write
from avispria.app.figure import LayerInfo
from avispria.core.landcover import CLASSES
from avispria.core.map_stats import Streamed, class_areas, height_bands, spread

STATS_FILE = "analysis/map_stats.json"
WHOLE_CELLS = 20_000_000  # read in one go below this; block by block above
OUTLINES: dict[str, tuple[str, str]] = {  # key: (file, what one outline is)
    "crowns": ("canopy/crowns.geojson", "tree crown"),
    "buildings": ("analysis/buildings.geojson", "building"),
    "roads": ("analysis/roads.geojson", "road"),
    "water": ("analysis/water.geojson", "water body"),
    "bare_land": ("analysis/bare_land.geojson", "patch of bare land"),
}


def _stamp(path: Path) -> list[int]:
    found = path.stat()
    return [found.st_size, found.st_mtime_ns]


def _cache(results: Path) -> dict[str, Any]:
    try:
        found = json.loads((results / STATS_FILE).read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def cached(
    results: Path, key: str, path: Path, work: Callable[[], dict[str, Any]]
) -> dict[str, Any]:
    """``work()``, or the numbers kept from an earlier run on this very file."""
    store = _cache(results)
    known = store.get(key)
    stamp = _stamp(path)
    if isinstance(known, dict) and known.get("stamp") == stamp:
        return dict(known.get("numbers") or {})
    numbers = work()
    store[key] = {"stamp": stamp, "numbers": numbers}
    (results / STATS_FILE).parent.mkdir(parents=True, exist_ok=True)
    safe_write.write_text(results / STATS_FILE, json.dumps(store, indent=1))
    return numbers


def _continuous(src: Any, info: LayerInfo, key: str) -> dict[str, Any]:
    cell_m2 = abs(src.res[0] * src.res[1])
    out: dict[str, Any] = {"kind": "continuous", "unit": info.unit, "cell_m": abs(src.res[0])}
    if src.width * src.height <= WHOLE_CELLS:
        values = np.ma.filled(src.read(1, masked=True).astype(float), np.nan)
        found = spread(values)
        if key == "chm":
            out["bands"] = height_bands(values, cell_m2)
    else:
        streamed = Streamed()
        windows = [w for _, w in src.block_windows(1)]
        for window in windows:
            streamed.add(src.read(1, window=window, masked=True))
        streamed.second()
        for window in windows:
            streamed.add_again(src.read(1, window=window, masked=True))
        found = streamed.result()
    if found is not None:
        out |= {"area_m2": found.cells * cell_m2, **found.record()}
    return out


def _classes(src: Any) -> dict[str, Any]:
    counts = np.zeros(256, dtype=np.int64)
    for _, window in src.block_windows(1):
        counts += np.bincount(src.read(1, window=window).ravel(), minlength=256)[:256]
    cell_m2 = abs(src.res[0] * src.res[1])
    areas = class_areas(counts, cell_m2)
    return {
        "kind": "classes",
        "cell_m": abs(src.res[0]),
        "area_m2": sum(areas.values()),
        "classes": [[CLASSES.get(k, (str(k), ()))[0], m2] for k, m2 in sorted(areas.items())],
    }


def _picture(src: Any) -> dict[str, Any]:
    """Size and cell of the orthophoto; the area with a picture, from its alpha band read at
    about 4000 pixels (exact to a fraction of a percent)."""
    out: dict[str, Any] = {
        "kind": "rgb",
        "width_px": src.width,
        "height_px": src.height,
        "cell_m": abs(src.res[0]),
    }
    if src.count >= 4:
        scale = max(1.0, max(src.width, src.height) / 4000)
        shape = (max(1, round(src.height / scale)), max(1, round(src.width / scale)))
        alpha = src.read(4, out_shape=shape, resampling=Resampling.nearest)
        cell_m2 = abs(src.res[0] * src.res[1]) * (src.width / shape[1]) * (src.height / shape[0])
        out["area_m2"] = float((alpha > 0).sum()) * cell_m2
    else:
        out["area_m2"] = abs(src.res[0] * src.res[1]) * src.width * src.height
    return out


def raster_numbers(results: Path, key: str, info: LayerInfo) -> dict[str, Any]:
    """The numbers of one map (see the module text); {} when its file cannot be read."""
    path = results / info.source

    def work() -> dict[str, Any]:
        with rasterio.open(path) as src:
            if info.kind == "rgb":
                return _picture(src)
            if info.kind == "classes":
                return _classes(src)
            return _continuous(src, info, key)

    try:
        return cached(results, f"map:{key}", path, work)
    except (OSError, ValueError, rasterio.errors.RasterioError):
        return {}


def _crs(results: Path) -> CRS | None:
    for rel in ("canopy/chm.tif", "odm_dem/dsm.tif", "odm_orthophoto/odm_orthophoto.tif"):
        if (results / rel).is_file():
            with rasterio.open(results / rel) as src:
                if src.crs:
                    return CRS.from_wkt(src.crs.to_wkt())
    return None


def _number(values: list[Any]) -> list[float]:
    return [float(v) for v in values if isinstance(v, int | float) and np.isfinite(v)]


def _median(values: list[float]) -> float | None:
    return float(np.median(values)) if values else None


def _outlines(path: Path, crs: CRS) -> dict[str, Any]:
    found = json.loads(path.read_text("utf-8"))
    move = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    areas: list[float] = []
    props: list[Mapping[str, Any]] = []
    for feature in found.get("features", []):
        shape = shapely.geometry.shape(feature["geometry"])
        mapped = shapely.transform(
            shape, lambda xy: np.column_stack(move.transform(xy[:, 0], xy[:, 1]))
        )
        areas.append(float(mapped.area))
        props.append(feature.get("properties") or {})
    out: dict[str, Any] = {"kind": "outlines", "count": len(areas), "area_m2": float(sum(areas))}
    if areas:
        out |= {
            "area_min_m2": float(min(areas)),
            "area_median_m2": float(np.median(areas)),
            "area_mean_m2": float(np.mean(areas)),
            "area_max_m2": float(max(areas)),
        }
    for name in ("height_m", "width_m", "length_m", "diameter_m", "floors"):
        values = _number([p.get(name) for p in props])
        if values:
            out[name] = {"median": _median(values), "max": max(values), "sum": sum(values)}
    kinds: dict[str, list[float]] = {}
    for p, area in zip(props, areas, strict=True):
        if isinstance(p.get("kind"), str):
            kinds.setdefault(p["kind"], []).append(area)
    if kinds:
        out["kinds"] = [[k, len(v), float(sum(v))] for k, v in sorted(kinds.items())]
    return out


def outline_numbers(results: Path, key: str) -> dict[str, Any]:
    """The numbers of one set of outlines; {} when there are none or they cannot be read."""
    if key not in OUTLINES:
        return {}
    path = results / OUTLINES[key][0]
    crs = _crs(results) if path.is_file() else None
    if crs is None:
        return {}
    try:
        return cached(results, f"outlines:{key}", path, lambda: _outlines(path, crs))
    except (OSError, ValueError, KeyError, TypeError, shapely.errors.ShapelyError):
        return {}
