# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""What changed since an earlier flight over the same place (core/change.py on two sets of
maps).

The earlier flight's surface model and land cover are read onto this flight's analysis grid,
lined up on unchanging ground, and compared. Written to ``analysis/change/``:
``height_change.tif`` (now minus then, m; empty where the difference is within the level of
detection) and ``change.tif`` (1 raised, 2 lowered); the numbers go into the analysis summary
as ``change``."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from rasterio.enums import Resampling

from avispria.adapters import safe_write
from avispria.app import drawn_areas as D
from avispria.app.labels_sources import results_of
from avispria.core import change as C
from avispria.core import colour_match as M
from avispria.core import landcover as lc
from avispria.core import waterbodies as W
from avispria.core.water_level import level_change

CHANGE_DIR = "analysis/change"
COLOURS = {C.RAISED: (40, 110, 220), C.LOWERED: (220, 70, 40)}


class ChangeError(ValueError):
    """The flights could not be compared; the message says why."""


def _earlier(earlier: Path) -> tuple[Path, Path]:
    results = results_of(earlier)
    dsm, cover = results / "odm_dem" / "dsm.tif", results / "analysis" / "landcover.tif"
    if not dsm.is_file():
        raise ChangeError(f"no surface model in {earlier}: give the earlier flight's maps folder")
    if not cover.is_file():
        raise ChangeError(f"no land cover in {earlier}: run the analyses on that flight first")
    return dsm, cover


def _surface(path: Path, maps: D.Maps) -> np.ndarray:
    values = D.read_layer(path, maps.crs, maps.grid, maps.classes.shape, (1,),
                          Resampling.bilinear)[0].astype(float)  # fmt: skip
    with rasterio.open(path) as src:
        nodata = src.nodata
    values[values == 0] = np.nan  # outside that flight's map
    if nodata is not None:
        values[values == nodata] = np.nan
    return values


def _write(path: Path, values: np.ndarray, maps: D.Maps, dtype: str, colours: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(
        path, "w", driver="GTiff", height=values.shape[0], width=values.shape[1], count=1,
        dtype=dtype, crs=maps.crs, transform=maps.grid, compress="deflate",
        nodata=0 if colours else np.nan,
    ) as dst:  # fmt: skip
        dst.write(values.astype(dtype), 1)
        if colours:
            dst.write_colormap(1, {k: (*rgb, 255) for k, rgb in COLOURS.items()})


def run_change(results: Path, earlier: Path) -> dict[str, Any]:
    """Compare these maps with an earlier flight's; returns the summary's ``change`` part."""
    dsm_then, cover_then = _earlier(earlier)
    maps = D.read_maps(results)
    if maps is None or maps.dsm is None:
        raise ChangeError("comparing needs this flight's maps and land cover: run the analyses")
    cell = abs(maps.grid.a)
    before = _surface(dsm_then, maps)
    classes_then = D.read_layer(cover_then, maps.crs, maps.grid, maps.classes.shape, (1,),
                                Resampling.nearest)[0]  # fmt: skip
    stable = C.stable_ground(classes_then, maps.classes)
    a = C.align(maps.dsm, before, stable, cell)
    found: dict[str, Any] = {"earlier": str(earlier), "alignment": _clean(asdict(a))}
    out = results / CHANGE_DIR
    if not a.ok:
        for name in ("height_change.tif", "change.tif", "lod.tif"):
            (out / name).unlink(missing_ok=True)
        return found | {"note": a.note}
    colour = _colour(results, earlier, maps, a, classes_then, out)
    change = C.height_change(maps.dsm, before, a, stable)
    lod = change.lod if change.lod is not None else np.full(maps.dsm.shape, a.lod_m)
    lod = np.where(np.isfinite(maps.dsm), lod, np.nan)
    _write(out / "lod.tif", lod, maps, "float32", colours=False)
    _write(out / "height_change.tif", change.dz, maps, "float32", colours=False)
    _write(out / "change.tif", change.code, maps, "uint8", colours=True)
    return found | {
        "raised_m2": round(change.raised_m2, 1),
        "lowered_m2": round(change.lowered_m2, 1),
        "raised_m3": round(change.raised_m3, 1),
        "lowered_m3": round(change.lowered_m3, 1),
        "transitions": C.transitions(classes_then, maps.classes, change.dz, cell),
        "colour": colour,
        "water_levels": _levels(maps, before, a, classes_then),
        "lod_median_m": round(float(np.nanmedian(lod)), 3),
        "lod_p90_m": round(float(np.nanpercentile(lod, 90)), 3),
        "method": "lined up on unchanging ground, changes beyond 1.96 x the spread left there, "
        "widened where the surfaces are rough "
        "(core/change.py)",
    }


def _levels(maps: D.Maps, before: np.ndarray, a: C.Alignment,
            classes_then: np.ndarray) -> list[dict[str, Any]]:  # fmt: skip
    """Each body of water's level then and now, read off its own bank in each flight."""
    if maps.dsm is None:
        return []
    cell = abs(maps.grid.a)
    aligned = C.moved(before, a.shift_rows, a.shift_cols) + a.dz_m
    found = []
    bodies = W.water_bodies(maps.classes, maps.height, cell)
    for body in bodies.bodies:
        water = (bodies.labels == body.id) & (maps.classes == lc.WATER)
        moved_by = level_change(maps.dsm, aligned, water, maps.classes, classes_then, cell,
                                a.lod_m)  # fmt: skip
        if moved_by is not None:
            found.append({"body": body.id, "kind": body.kind, **asdict(moved_by)})
    return found


PLANTS = (lc.GRASS, lc.SHRUB, lc.TREE)
ORTHO = "odm_orthophoto/odm_orthophoto.tif"


def _colour(results: Path, earlier: Path, maps: D.Maps, a: C.Alignment, classes_then: np.ndarray,
            out: Path) -> dict[str, Any]:  # fmt: skip
    """The plants' greenness then and now, the earlier colours matched to this flight's."""
    path = results_of(earlier) / ORTHO
    if not path.is_file():
        return {"note": "no orthophoto in the earlier flight: colours not compared"}
    rgb = D.read_layer(path, maps.crs, maps.grid, maps.classes.shape, (1, 2, 3),
                       Resampling.average).astype(float)  # fmt: skip
    then = np.dstack([C.moved(band, a.shift_rows, a.shift_cols) for band in rgb])
    then[then.sum(axis=-1) <= 0] = np.nan
    stable = C.stable_ground(classes_then, maps.classes)
    match = M.fit_bands(maps.rgb, then, stable)
    if not match.ok:
        (out / "greenness_change.tif").unlink(missing_ok=True)
        return {"match": _clean(asdict(match)), "note": match.note}
    plants = np.isin(maps.classes, PLANTS) | np.isin(classes_then, PLANTS)
    green = M.green_change(maps.rgb, M.matched(then, match), stable, plants, abs(maps.grid.a))
    _write(out / "greenness_change.tif", green.dgcc, maps, "float32", colours=False)
    return {
        "match": _clean(asdict(match)),
        "lod_points": None if green.lod != green.lod else green.lod,
        "greener_m2": green.greener_m2,
        "paler_m2": green.paler_m2,
    }


def _clean(record: dict[str, Any]) -> dict[str, Any]:
    return {k: None if isinstance(v, float) and v != v else v for k, v in record.items()}


def save_change(results: Path, earlier: Path) -> dict[str, Any]:
    """``run_change``, and its part of the analysis summary brought up to date."""
    found = run_change(results, earlier)
    path = results / "analysis" / "surface_summary.json"
    if path.is_file():
        summary = json.loads(path.read_text("utf-8"))
        summary["change"] = found
        safe_write.write_text(path, json.dumps(summary, indent=2))
    return found


def describe_change(found: dict[str, Any]) -> list[str]:
    """The comparison in plain lines (command line, screen)."""
    lines = [str(found["alignment"]["note"])]
    if found.get("note"):
        return lines
    lod = found["alignment"]["lod_m"]
    rough = found.get("lod_p90_m")
    t = found["transitions"]
    lines += [
        f"Changes smaller than {lod:.2f} m on smooth ground are within the noise and not "
        "counted"
        + (
            "."
            if rough is None
            else f"; on rough ground (crowns, steep banks) up to "
            f"{rough:.2f} m or more (the map lod.tif)."
        ),
        f"Raised: {found['raised_m2']:,.0f} m2, {found['raised_m3']:,.0f} m3 (growth, building, "
        "deposits)",
        f"Lowered: {found['lowered_m2']:,.0f} m2, {found['lowered_m3']:,.0f} m3 (felling, "
        "erosion, harvest)",
        f"Water to land: {t['water_to_land_m2']:,.0f} m2; land to water: "
        f"{t['land_to_water_m2']:,.0f} m2",
        f"Trees lost: {t['trees_lost_m2']:,.0f} m2; trees gained: {t['trees_gained_m2']:,.0f} m2",
    ]
    for w in found.get("water_levels") or []:
        verdict = "beyond the noise" if w["beyond_noise"] else "within the noise"
        lines.append(f"Water body {w['body']} ({w['kind']}): level {w['change_m']:+.2f} m since "
                     f"then ({verdict})")  # fmt: skip
    colour = found.get("colour") or {}
    if colour.get("note"):
        lines.append(str(colour["note"]))
    elif colour:
        lines += [
            str(colour["match"]["note"]),
            f"Plants greener: {colour['greener_m2']:,.0f} m2; paler: {colour['paler_m2']:,.0f} "
            f"m2 (green share changed by more than {colour['lod_points']} points; a colour "
            "change, not a diagnosis)",
        ]
    return lines
