# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The maps against checkpoints measured on the ground (core/accuracy.py).

The points come as a CSV: a name, latitude, longitude and the measured height (in the same
height reference as the maps, or the difference shows as a bias), and, where the point's target
was read off the orthophoto, ``map_lat`` and ``map_lon``. Written: ``analysis/accuracy/
checkpoints.csv`` (each point's errors) and the summary's ``accuracy``."""

from __future__ import annotations

import csv
import io
import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import rasterio
from pyproj import Transformer

from avispria.adapters import safe_write
from avispria.core.accuracy import Measured, accuracy
from avispria.core.geometry import LocalFrame, utm_crs_for

TABLE = "analysis/accuracy/checkpoints.csv"
DSM = "odm_dem/dsm.tif"
NAMES = {
    "name": ("name", "id", "point", "label"),
    "lat": ("lat", "latitude", "y"),
    "lon": ("lon", "lng", "long", "longitude", "x"),
    "height": ("height", "z", "elevation", "elev", "h", "alt", "altitude"),
    "map_lat": ("map_lat", "map_latitude"),
    "map_lon": ("map_lon", "map_lng", "map_longitude"),
}


class AccuracyError(ValueError):
    """The checkpoints could not be used; the message says why."""


@dataclass(frozen=True)
class Point:
    name: str
    lat: float
    lon: float
    height: float
    map_lat: float | None = None
    map_lon: float | None = None


def _columns(header: list[str]) -> dict[str, int]:
    low = [h.strip().lower() for h in header]
    found = {
        key: next((low.index(n) for n in names if n in low), -1) for key, names in NAMES.items()
    }
    for key in ("lat", "lon", "height"):
        if found[key] < 0:
            raise AccuracyError(
                f"the points file has no {key} column (it has: {', '.join(header)})"
            )
    return found


def read_points(path: Path) -> list[Point]:
    try:
        rows = list(csv.reader(io.StringIO(path.read_text("utf-8-sig"))))
    except (OSError, UnicodeDecodeError) as exc:
        raise AccuracyError(f"the points file could not be read: {exc}") from exc
    if len(rows) < 2:
        raise AccuracyError("the points file has no points")
    col = _columns(rows[0])

    def cell(row: list[str], key: str) -> str:
        i = col[key]
        return row[i].strip() if 0 <= i < len(row) else ""

    points = []
    for n, row in enumerate(rows[1:], start=2):
        if not any(v.strip() for v in row):
            continue
        try:
            extra = [float(cell(row, k)) if cell(row, k) else None for k in ("map_lat", "map_lon")]
            name = cell(row, "name") or f"point {n - 1}"
            where = [float(cell(row, k)) for k in ("lat", "lon", "height")]
            points.append(Point(name, *where, *extra))
        except ValueError:
            raise AccuracyError(f"line {n} of the points file is not numbers: {row}") from None
    return points


def _measure(points: list[Point], dsm: Path) -> list[tuple[Point, float | None, Measured]]:
    with rasterio.open(dsm) as src:
        to_map = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True)
        xy = [to_map.transform(p.lon, p.lat) for p in points]
        left, bottom, right, top = src.bounds
        heights: list[float | None] = []
        for (x, y), value in zip(xy, src.sample(xy), strict=True):
            z = float(value[0])
            inside = left <= x <= right and bottom <= y <= top
            bad = not math.isfinite(z) or (src.nodata is not None and z == src.nodata) or z == 0
            heights.append(None if bad or not inside else z)
    frame = LocalFrame(utm_crs_for(points[0].lon, points[0].lat))
    out = []
    for p, z in zip(points, heights, strict=True):
        dx = dy = None
        if p.map_lat is not None and p.map_lon is not None and z is not None:
            xs, ys = frame.to_local([p.lon, p.map_lon], [p.lat, p.map_lat])
            dx, dy = float(xs[1] - xs[0]), float(ys[1] - ys[0])
        dz = None if z is None else z - p.height
        out.append((p, z, Measured(p.name, dz, dx, dy)))
    return out


def run_accuracy(results: Path, points_file: Path) -> dict[str, Any]:
    dsm = results / DSM
    if not dsm.is_file():
        raise AccuracyError("there is no surface model to check: make the maps first")
    measured = _measure(read_points(points_file), dsm)
    found = accuracy([m for _, _, m in measured])
    table = io.StringIO()
    writer = csv.writer(table, lineterminator="\n")
    writer.writerow(["name", "lat", "lon", "measured_m", "map_m", "dz_m", "dx_m", "dy_m"])
    for p, z, m in measured:
        errors = ("" if v is None else round(v, 3) for v in (m.dz, m.dx, m.dy))
        writer.writerow([p.name, p.lat, p.lon, p.height, "" if z is None else round(z, 3), *errors])
    (results / TABLE).parent.mkdir(parents=True, exist_ok=True)
    safe_write.write_text(results / TABLE, table.getvalue())
    return {
        "points": len(measured),
        "vertical": None if found.vertical is None else asdict(found.vertical),
        "horizontal": None if found.horizontal is None else asdict(found.horizontal),
        "notes": found.notes,
        "method": "surface model minus measured height; map position minus measured position "
        "(ASPRS 2023, NSSDA 95 %: 1.96 RMSEz, 1.7308 RMSEr) (core/accuracy.py)",
    }


def save_accuracy(results: Path, points_file: Path) -> dict[str, Any]:
    found = run_accuracy(results, points_file)
    path = results / "analysis" / "surface_summary.json"
    if path.is_file():
        summary = json.loads(path.read_text("utf-8"))
        summary["accuracy"] = found
        safe_write.write_text(path, json.dumps(summary, indent=2))
    return found


def describe_accuracy(found: dict[str, Any]) -> list[str]:
    lines = []
    v, h = found.get("vertical"), found.get("horizontal")
    if v:
        lines.append(f"Heights at {v['n']} points: RMSEz {v['rmse_m']:.3f} m (95 %: "
                     f"{v['accuracy95_m']:.3f} m); mean error {v['mean_m']:+.3f} m, spread "
                     f"{v['sd_m']:.3f} m")  # fmt: skip
    if h:
        lines.append(f"Positions at {h['n']} points: RMSEr {h['rmse_r_m']:.3f} m (95 %: "
                     f"{h['accuracy95_m']:.3f} m); east {h['rmse_x_m']:.3f} m, north "
                     f"{h['rmse_y_m']:.3f} m")  # fmt: skip
    if not v and not h:
        lines.append("No checkpoint falls on the maps.")
    return lines + list(found.get("notes") or [])
