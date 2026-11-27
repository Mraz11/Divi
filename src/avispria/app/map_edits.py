# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Buildings, roads, the 3-30-300 rule and the symptom checks corrected by hand: the steps as
saved (``results/edits/<name>.json``, longitude/latitude), and placed on the analysis grid.

* ``buildings.json``: draw (ring), remove, height (with ``height_m``), green, not-green (points)
* ``roads.json``: draw (``line`` and ``width_m``), remove (point)
* ``rule.json``: not-home and home (points), green and not-green (rings), settings (the last
  one counts: ``reach_m``, ``min_green_m2``, ``canopy_target_pct``)
* ``symptoms.json``: verdict (point and ``verdict``: symptoms, healthy or unsure)
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
from pyproj import Transformer
from rasterio.features import rasterize
from rasterio.transform import Affine, rowcol
from scipy import ndimage as ndi

from avispria.app.edits import EditError, EditFile
from avispria.core.surface_edits import BuildingStep, RoadStep, RuleInputs, SurfaceEdits

BUILDINGS, ROADS, RULE, SYMPTOMS = "buildings", "roads", "rule", "symptoms"
SETTINGS: dict[str, tuple[str, str, float, float]] = {  # key -> label, unit, lowest, highest
    "reach_m": ("Green space within", "m", 50.0, 1000.0),
    "min_green_m2": ("Smallest green space", "m²", 100.0, 50_000.0),
    "canopy_target_pct": ("Canopy target", "%", 5.0, 80.0),
}
DEFAULTS = {"reach_m": 300.0, "min_green_m2": 5000.0, "canopy_target_pct": 30.0}
VERDICTS = ("symptoms", "healthy", "unsure")
ROAD_WIDTH_M = (2.0, 40.0)


def point(kind: str, lon: float, lat: float, **extra: Any) -> dict[str, Any]:
    return {"kind": kind, "lon": round(lon, 8), "lat": round(lat, 8), **extra}


def area(kind: str, ring: Sequence[tuple[float, float]]) -> dict[str, Any]:
    if len(ring) < 3:
        raise EditError("an area needs at least three corners")
    return {"kind": kind, "ring": [[round(a, 8), round(b, 8)] for a, b in ring]}


def road(line: Sequence[tuple[float, float]], width_m: float) -> dict[str, Any]:
    if len(line) < 2:
        raise EditError("a road needs at least two points")
    if not ROAD_WIDTH_M[0] <= width_m <= ROAD_WIDTH_M[1]:
        raise EditError(f"a road is {ROAD_WIDTH_M[0]:g} to {ROAD_WIDTH_M[1]:g} m wide")
    return {
        "kind": "draw",
        "line": [[round(a, 8), round(b, 8)] for a, b in line],
        "width_m": float(width_m),
    }


def height(lon: float, lat: float, metres: float) -> dict[str, Any]:
    if not 1.0 <= metres <= 400.0:
        raise EditError("a building's height is 1 to 400 m")
    return point("height", lon, lat, height_m=float(metres))


def verdict(lon: float, lat: float, said: str) -> dict[str, Any]:
    if said not in VERDICTS:
        raise EditError(f"a verdict is one of {', '.join(VERDICTS)}")
    return point("verdict", lon, lat, verdict=said)


def check_settings(values: Mapping[str, Any]) -> dict[str, float]:
    out = {}
    for key, value in values.items():
        if key not in SETTINGS:
            raise EditError(f"{key} is not a 3-30-300 setting")
        label, unit, low, high = SETTINGS[key]
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise EditError(f"{label}: not a number ({value!r})") from None
        if not low <= number <= high:
            raise EditError(f"{label} must be between {low:g} and {high:g} {unit}")
        out[key] = number
    return out


def settings_step(values: Mapping[str, Any]) -> dict[str, Any]:
    return {"kind": "settings", "values": check_settings(values)}


def settings(raw: Sequence[Mapping[str, Any]]) -> dict[str, float]:
    for step in reversed(raw):
        if step.get("kind") == "settings":
            return check_settings(step.get("values") or {})
    return {}


class Grid:
    """Places steps on the analysis grid."""

    def __init__(self, grid: Affine, crs: object, shape: tuple[int, int]) -> None:
        self.grid, self.shape = grid, shape
        self.cell = abs(grid.a)
        self.to_map = Transformer.from_crs("EPSG:4326", crs, always_xy=True)

    def cell_of(self, step: Mapping[str, Any]) -> tuple[int, int]:
        x, y = self.to_map.transform(float(step["lon"]), float(step["lat"]))
        if not (math.isfinite(x) and math.isfinite(y)):
            return -1, -1  # nowhere near this map: the step finds nothing
        r, c = rowcol(self.grid, x, y)
        return int(r), int(c)

    def mask_of(self, rings: Sequence[Sequence[Sequence[float]]]) -> np.ndarray | None:
        polygons = []
        for ring in rings:
            xy = [self.to_map.transform(float(a), float(b)) for a, b in ring]
            polygons.append(({"type": "Polygon", "coordinates": [[*xy, xy[0]]]}, 1))
        if not polygons:
            return None
        return rasterize(polygons, out_shape=self.shape, transform=self.grid, dtype="uint8") > 0

    def road_of(self, line: Sequence[Sequence[float]], width_m: float) -> np.ndarray:
        xy = [self.to_map.transform(float(a), float(b)) for a, b in line]
        centre = rasterize(
            [({"type": "LineString", "coordinates": xy}, 1)],
            out_shape=self.shape,
            transform=self.grid,
            dtype="uint8",
            all_touched=True,
        )
        if not centre.any():
            return np.zeros(self.shape, bool)
        return np.asarray(ndi.distance_transform_edt(centre == 0) * self.cell <= width_m / 2)


def _steps(results: Any, name: str) -> list[dict[str, Any]]:
    return EditFile(results, name).steps


def load(results: Any, grid: Affine, crs: object, shape: tuple[int, int]) -> SurfaceEdits:
    """The buildings, roads and 3-30-300 corrections on the grid; raises EditError."""
    on = Grid(grid, crs, shape)
    buildings = []
    for s in _steps(results, BUILDINGS):
        if s.get("kind") == "draw":
            buildings.append(BuildingStep("draw", mask=on.mask_of([s["ring"]])))
        else:
            buildings.append(
                BuildingStep(s["kind"], cell=on.cell_of(s), height_m=s.get("height_m"))
            )
    roads = []
    for s in _steps(results, ROADS):
        if s.get("kind") == "draw":
            width = float(s["width_m"])
            roads.append(RoadStep("draw", mask=on.road_of(s["line"], width), width_m=width))
        else:
            roads.append(RoadStep("remove", cell=on.cell_of(s)))
    raw = _steps(results, RULE)
    rule = RuleInputs(
        **settings(raw),
        not_homes=tuple(on.cell_of(s) for s in raw if s.get("kind") == "not-home"),
        homes=tuple(on.cell_of(s) for s in raw if s.get("kind") == "home"),
        green=on.mask_of([s["ring"] for s in raw if s.get("kind") == "green"]),
        not_green=on.mask_of([s["ring"] for s in raw if s.get("kind") == "not-green"]),
    )
    return SurfaceEdits(tuple(buildings), tuple(roads), rule)


def counts(results: Any) -> dict[str, int]:
    """How many corrections each file holds (for the summary)."""
    return {name: len(_steps(results, name)) for name in (BUILDINGS, ROADS, RULE)}
