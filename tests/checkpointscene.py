# SPDX-FileCopyrightText: 2026 Divi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Checkpoints measured on the ground over the test scene, for the accuracy tests."""

from __future__ import annotations

import csv
from pathlib import Path

import rasterio
from pyproj import Transformer


def checkpoints(root: Path, folder: Path, off_m: float = 0.2, n: int = 6) -> Path:
    """Points on the map, measured ``off_m`` lower than the surface model, the last one off it;
    each target read off the orthophoto 3 cm east of where it was measured."""
    with rasterio.open(root / "odm_dem" / "dsm.tif") as src:
        left, bottom, right, top = src.bounds
        to_ll = Transformer.from_crs(src.crs, "EPSG:4326", always_xy=True)
        rows = []
        for i in range(n):
            x = left + (right - left) * (i + 1) / (n + 2)
            y = bottom + (top - bottom) * 0.5
            z = next(src.sample([(x, y)]))[0]
            lon, lat = to_ll.transform(x, y)
            mlon, mlat = to_ll.transform(x + 0.03, y)
            rows.append([f"CP{i}", f"{lat:.8f}", f"{lon:.8f}", f"{z - off_m:.3f}",
                         f"{mlat:.8f}", f"{mlon:.8f}"])  # fmt: skip
        lon, lat = to_ll.transform(right + 500, top + 500)
        rows.append(["far", f"{lat:.8f}", f"{lon:.8f}", "10.0", "", ""])
    path = folder / "checkpoints.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["name", "latitude", "longitude", "height", "map_lat", "map_lon"])
        writer.writerows(rows)
    return path
