# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A quick look at the land cover with other class limits and the painted areas, before the
analyses run again: only the classification (no trees, buildings or roads), on the same inputs
as the analysis (canopy height, orthophoto colours, the photos' shadows), written to
``results/edits/landcover_preview.tif`` for the map, with the share of each class.

The inputs are read once per set of maps and kept in memory, so moving a limit takes about as
long as the classification itself (well under a second on a few hectares).
"""

from __future__ import annotations

import json
import threading
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from rasterio.transform import Affine

from avispria.app.canopy_workflow import CANOPY_DIR, _colour, _onto
from avispria.app.landcover_edits import painted, with_limits
from avispria.app.surface_workflow import ANALYSIS_DIR, _provenance, _suns, _write_raster
from avispria.core.cover_parts import open_water
from avispria.core.crowns import LOW_SUN_DEG
from avispria.core.landcover import classify, paint
from avispria.core.profiles import Profile, profile
from avispria.core.shade import shadow_mask

PREVIEW = "edits/landcover_preview.tif"


@dataclass(frozen=True)
class Inputs:
    height: np.ndarray
    rgb: np.ndarray | None
    shadow: np.ndarray | None
    grid: Affine
    crs: object
    prof: Profile  # the profile the analysis used, before any limits set by hand
    ground_estimated: bool
    colour_trust: float
    water: np.ndarray | None = None  # open water found from the colours


@dataclass(frozen=True)
class Look:
    shares: dict[str, float]  # % of the mapped area per class
    before: dict[str, float]  # the same from the last analysis
    confidence: float  # mean, 0-100
    path: Path


_CACHE: dict[tuple[str, int, int], Inputs] = {}
_LOCK = threading.Lock()


def _json(path: Path) -> dict[str, Any]:
    try:
        found = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def inputs(results: Path) -> Inputs:
    """The analysis's inputs for ``results`` (read once per version of the maps)."""
    chm = results / CANOPY_DIR / "chm.tif"
    summary_path = results / ANALYSIS_DIR / "surface_summary.json"
    try:
        key = (str(results), chm.stat().st_mtime_ns, summary_path.stat().st_mtime_ns)
    except OSError as exc:
        raise ValueError("the land cover is not made yet: run the analyses first") from exc
    with _LOCK:
        if key in _CACHE:
            return _CACHE[key]
    summary = _json(summary_path)
    with rasterio.open(chm) as src:
        height = src.read(1).astype(float)
        grid, crs = src.transform, src.crs
    cell = abs(grid.a)
    rgb = _colour(results, height.shape, grid, crs)
    sun, _ = _suns(_provenance(results), grid, crs, height.shape)
    shadow = None
    dsm = _onto(results / "odm_dem" / "dsm.tif", height.shape, grid, crs)
    if sun is not None:
        shadow = shadow_mask(dsm, cell, *sun)
    water = None if rgb is None else open_water(rgb, cell, dsm) & np.isfinite(height)
    off = set(summary.get("switched_off") or ())
    base = profile(str(summary.get("profile") or "forest"))
    base = replace(base, buildings=base.buildings and "buildings" not in off)
    canopy = _json(results / CANOPY_DIR / "canopy_summary.json")
    found = Inputs(
        height,
        None if rgb is None else np.nan_to_num(rgb),
        shadow,
        grid,
        crs,
        base,
        canopy.get("ground_source") == "estimated",
        0.7 if sun is not None and sun[0] < LOW_SUN_DEG else 1.0,
        water,
    )
    with _LOCK:
        _CACHE.clear()
        _CACHE[key] = found
    return found


def look(results: Path, steps: Sequence[Mapping[str, Any]]) -> Look:
    """The land cover as ``steps`` (limits, painted areas) would make it; raises ValueError."""
    got = inputs(results)
    prof = with_limits(got.prof, steps)
    cell = abs(got.grid.a)
    cover = classify(
        got.height,
        cell,
        prof,
        got.rgb,
        got.shadow,
        got.ground_estimated,
        got.colour_trust,
        got.water,
    )
    areas = painted(steps, got.grid, got.crs, got.height.shape)
    if areas:
        cover = paint(cover, areas)
    path = results / PREVIEW
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_raster(path, cover.classes, got.grid, got.crs, colours=True)
    valid = cover.classes > 0
    mean = float(cover.confidence[valid].mean()) if valid.any() else 0.0
    before = _json(results / ANALYSIS_DIR / "surface_summary.json").get("metrics") or {}
    return Look(cover.shares(), dict(before.get("cover_pct") or {}), round(mean, 1), path)
