# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Hand corrections kept next to the maps, in ``results/edits/``, with undo and redo.

* ``trees.json``: tree steps (add, remove, move, set values, rows of a field table)
* ``ground.json``: ground marks ("ground here" points, "not ground" areas)
* ``checked.json``: the analyses a person marked as checked, and when

Places are stored as longitude and latitude (WGS 84), so the corrections still find their trees
and areas when the maps are made again or cut. Every change keeps the list before it, so undo
and redo are a step back or forward; "Reset to automatic" is a change too (and can be undone).
The automatic results are never changed: the corrections are applied each time the analysis
runs (core/tree_edits.py, core/ground_edits.py).
"""

from __future__ import annotations

import csv
import json
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from pyproj import Transformer
from rasterio.features import rasterize
from rasterio.transform import Affine, rowcol

from avispria.adapters import safe_write
from avispria.core.tree_edits import SETTABLE, Step

EDITS_DIR = "edits"
HISTORY = 100  # undo steps kept
TREES, GROUND = "trees", "ground"
HEIGHTS = ("height_m", "height", "h", "tree_height")
DBHS = ("dbh_cm", "dbh", "d_cm", "diameter_cm")
CROWNS = ("crown_diameter_m", "crown_m", "crown_width_m", "cd")
SPECIES = ("species", "name", "species_name")


class EditError(ValueError):
    """An edit could not be read or made; the message says why."""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class EditFile:
    """One analysis's corrections: the current steps, and what undo and redo would bring back."""

    def __init__(self, results: Path, name: str) -> None:
        self.path = results / EDITS_DIR / f"{name}.json"
        self.data = self._read()

    def _read(self) -> dict[str, Any]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raw = {}
        except (OSError, ValueError) as exc:
            raise EditError(f"{self.path} could not be read: {exc}") from None
        if not isinstance(raw, dict):
            raw = {}
        return {
            "steps": list(raw.get("steps") or []),
            "history": list(raw.get("history") or []),
            "future": list(raw.get("future") or []),
        }

    @property
    def steps(self) -> list[dict[str, Any]]:
        return list(self.data["steps"])

    @property
    def can_undo(self) -> bool:
        return bool(self.data["history"])

    @property
    def can_redo(self) -> bool:
        return bool(self.data["future"])

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        safe_write.write_text(self.path, json.dumps(self.data | {"version": 1}, indent=1))

    def change(self, steps: Sequence[dict[str, Any]]) -> None:
        self.data["history"] = [*self.data["history"], self.data["steps"]][-HISTORY:]
        self.data["steps"], self.data["future"] = list(steps), []
        self._save()

    def add(self, step: dict[str, Any]) -> None:
        self.change([*self.data["steps"], step | {"at": _now()}])

    def undo(self) -> bool:
        if not self.can_undo:
            return False
        self.data["future"] = [*self.data["future"], self.data["steps"]]
        self.data["steps"] = self.data["history"].pop()
        self._save()
        return True

    def redo(self) -> bool:
        if not self.can_redo:
            return False
        self.data["history"] = [*self.data["history"], self.data["steps"]]
        self.data["steps"] = self.data["future"].pop()
        self._save()
        return True

    def reset(self) -> None:
        if self.data["steps"]:
            self.change([])


def mtime(results: Path, name: str) -> float | None:
    try:
        return (results / EDITS_DIR / f"{name}.json").stat().st_mtime
    except OSError:
        return None


# ---- trees -------------------------------------------------------------------------------


def tree_step(
    kind: str,
    lon: float,
    lat: float,
    to: tuple[float, float] | None = None,
    values: dict[str, Any] | None = None,
) -> dict[str, Any]:
    step: dict[str, Any] = {"kind": kind, "lon": round(lon, 8), "lat": round(lat, 8)}
    if to is not None:
        step |= {"to_lon": round(to[0], 8), "to_lat": round(to[1], 8)}
    if values:
        step["values"] = {k: v for k, v in values.items() if k in SETTABLE}
    return step


def tree_steps(raw: Sequence[dict[str, Any]], crs: object) -> list[Step]:
    """The stored steps in the map's coordinates."""
    to_map = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    out = []
    for item in raw:
        x, y = to_map.transform(float(item["lon"]), float(item["lat"]))
        to_x = to_y = None
        if item.get("to_lon") is not None:
            to_x, to_y = to_map.transform(float(item["to_lon"]), float(item["to_lat"]))
        out.append(Step(item["kind"], x, y, to_x, to_y, dict(item.get("values") or {})))
    return out


def _column(cols: dict[str, str], names: Sequence[str]) -> str | None:
    return next((cols[n] for n in names if n in cols), None)


def read_field_table(path: Path) -> list[dict[str, Any]]:
    """A field table (CSV) as tree steps: each row sets the values of the tree at its place,
    or adds one where there is none. Columns: lat and lon; any of height_m, dbh_cm,
    crown_diameter_m, species, notes."""
    try:
        with path.open(newline="", encoding="utf-8-sig") as handle:
            rows = list(csv.DictReader(handle))
    except (OSError, UnicodeDecodeError) as exc:
        raise EditError(f"{path.name} could not be read: {exc}") from None
    if not rows:
        raise EditError(f"{path.name} has no trees in it")
    cols = {c.strip().lower(): c for c in rows[0] if c}
    lat, lon = _column(cols, ("lat", "latitude")), _column(cols, ("lon", "lng", "longitude"))
    if lat is None or lon is None:
        raise EditError(f"{path.name} needs lat and lon columns (WGS 84, as a GPS gives them)")
    named = {
        "height_m": _column(cols, HEIGHTS),
        "dbh_cm": _column(cols, DBHS),
        "diameter_m": _column(cols, CROWNS),
        "species": _column(cols, SPECIES),
        "notes": _column(cols, ("notes", "note", "comment")),
    }
    steps = []
    for n, row in enumerate(rows, start=2):
        try:
            where = float(row[lon]), float(row[lat])
            values: dict[str, Any] = {}
            for key, col in named.items():
                text = (row.get(col) or "").strip() if col else ""
                if text:
                    values[key] = text if key in ("species", "notes") else float(text)
        except ValueError:
            raise EditError(f"{path.name}, line {n}: a number could not be read") from None
        if not (-180 <= where[0] <= 180 and -90 <= where[1] <= 90):
            raise EditError(f"{path.name}, line {n}: lat and lon are not a place on Earth")
        steps.append(tree_step("field", *where, values=values))
    return steps


# ---- ground -------------------------------------------------------------------------------


def ground_point(lon: float, lat: float) -> dict[str, Any]:
    return {"kind": "ground", "lon": round(lon, 8), "lat": round(lat, 8)}


def not_ground(ring: Sequence[tuple[float, float]]) -> dict[str, Any]:
    if len(ring) < 3:
        raise EditError("an area needs at least three corners")
    return {"kind": "not-ground", "ring": [[round(a, 8), round(b, 8)] for a, b in ring]}


def ground_marks(
    raw: Sequence[dict[str, Any]], grid: Affine, crs: object, shape: tuple[int, int]
) -> tuple[list[tuple[int, int]], np.ndarray | None, int]:
    """The marks on the grid: "ground here" cells, the "not ground" mask, and the area count."""
    to_map = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    points, polygons = [], []
    for item in raw:
        if item.get("kind") == "ground":
            x, y = to_map.transform(float(item["lon"]), float(item["lat"]))
            if np.isfinite(x) and np.isfinite(y):  # else nowhere near this map
                r, c = rowcol(grid, x, y)
                points.append((int(r), int(c)))
        elif item.get("kind") == "not-ground":
            ring = [to_map.transform(float(a), float(b)) for a, b in item["ring"]]
            polygons.append({"type": "Polygon", "coordinates": [[*ring, ring[0]]]})
    mask = (
        rasterize(((p, 1) for p in polygons), out_shape=shape, transform=grid, dtype="uint8") > 0
        if polygons
        else None
    )
    return points, mask, len(polygons)


# ---- checked --------------------------------------------------------------------------------


def checked(results: Path) -> dict[str, str]:
    try:
        raw = json.loads((results / EDITS_DIR / "checked.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in raw.items()} if isinstance(raw, dict) else {}


def mark_checked(results: Path, key: str, done: bool = True) -> None:
    marks = checked(results)
    if done:
        marks[key] = _now()
    else:
        marks.pop(key, None)
    path = results / EDITS_DIR / "checked.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    safe_write.write_text(path, json.dumps(marks, indent=1))


def lonlat_of(crs: object) -> Callable[[float, float], tuple[float, float]]:
    """Map coordinates to longitude and latitude."""
    back = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    return lambda x, y: back.transform(x, y)
