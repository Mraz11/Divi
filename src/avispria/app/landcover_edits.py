# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Land cover corrected by hand: areas painted with a class, and the class limits (thresholds).

Both are steps in ``results/edits/landcover.json`` (with undo, like the tree and ground
corrections). A ``paint`` step is an area (longitude/latitude corners) and a class; a
``thresholds`` step sets some of the profile's limits, and the last one counts. The analysis
classifies with the limits, then paints the areas over the result, in order.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import Any

import numpy as np
from pyproj import Transformer
from rasterio.features import rasterize
from rasterio.transform import Affine

from avispria.app.edits import EditError
from avispria.core.landcover import CLASSES, PAINTABLE
from avispria.core.profiles import Profile

LANDCOVER = "landcover"
# limit -> (label, unit, lowest, highest, step); the ranges keep the rules meaningful
LIMITS: dict[str, tuple[str, str, float, float, float]] = {
    "low_m": ("Ground level ends at", "m", 0.1, 2.0, 0.05),
    "raised_m": ("Trees and buildings start at", "m", 1.0, 6.0, 0.1),
    "green_threshold": ("Green from (excess green)", "", -0.05, 0.2, 0.005),
    "flat_spread_m": ("Smooth (built) below", "m", 0.05, 0.5, 0.01),
    "building_min_m2": ("Smallest building", "m²", 2.0, 100.0, 1.0),
}


def paint_step(code: int, ring: Sequence[tuple[float, float]]) -> dict[str, Any]:
    if code not in PAINTABLE:
        raise EditError(f"{CLASSES.get(code, ('class ' + str(code),))[0]} cannot be painted")
    if len(ring) < 3:
        raise EditError("an area needs at least three corners")
    return {
        "kind": "paint",
        "class": int(code),
        "ring": [[round(a, 8), round(b, 8)] for a, b in ring],
    }


def check_limits(values: Mapping[str, Any]) -> dict[str, float]:
    """The limits that can be set, as numbers within their ranges; raises EditError."""
    out: dict[str, float] = {}
    for key, value in values.items():
        if key not in LIMITS:
            raise EditError(f"{key} is not a class limit")
        label, unit, low, high, _ = LIMITS[key]
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise EditError(f"{label}: not a number ({value!r})") from None
        if not low <= number <= high:
            raise EditError(f"{label} must be between {low:g} and {high:g} {unit}".rstrip())
        out[key] = number
    if out.get("low_m", 0) >= out.get("raised_m", float("inf")):
        raise EditError("ground level must end below where trees and buildings start")
    return out


def thresholds_step(values: Mapping[str, Any]) -> dict[str, Any]:
    return {"kind": "thresholds", "values": check_limits(values)}


def limits(raw: Sequence[Mapping[str, Any]]) -> dict[str, float]:
    """The limits set by the last thresholds step (empty: the profile's own)."""
    for step in reversed(raw):
        if step.get("kind") == "thresholds":
            return check_limits(step.get("values") or {})
    return {}


def with_limits(prof: Profile, raw: Sequence[Mapping[str, Any]]) -> Profile:
    found = limits(raw)
    merged = replace(prof, **found) if found else prof
    if merged.low_m >= merged.raised_m:
        raise EditError("ground level must end below where trees and buildings start")
    return merged


def painted(
    raw: Sequence[Mapping[str, Any]], grid: Affine, crs: object, shape: tuple[int, int]
) -> list[tuple[np.ndarray, int]]:
    """The painted areas on the grid, in order: (mask, class)."""
    to_map = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    out = []
    for step in raw:
        if step.get("kind") != "paint":
            continue
        ring = [to_map.transform(float(a), float(b)) for a, b in step["ring"]]
        polygon = {"type": "Polygon", "coordinates": [[*ring, ring[0]]]}
        mask = rasterize([(polygon, 1)], out_shape=shape, transform=grid, dtype="uint8") > 0
        out.append((mask, int(step["class"])))
    return out


def record(
    raw: Sequence[Mapping[str, Any]], areas: Sequence[tuple[np.ndarray, int]], cell_m: float
) -> dict[str, Any] | None:
    """What the summary says about the corrections (None without any)."""
    found = limits(raw)
    if not areas and not found:
        return None
    by_class: dict[str, float] = {}
    for mask, code in areas:
        name = CLASSES[code][0]
        by_class[name] = round(by_class.get(name, 0.0) + float(mask.sum()) * cell_m**2, 1)
    return {"painted_areas": len(areas), "painted_m2": by_class, "limits": found}
