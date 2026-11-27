# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""All corrections made by hand, together: what they changed (in words, for the report, the map
images and the export), their record (``results/analysis/corrections.json``, and in the
provenance), one map layer of them (for the GeoPackage), and copying them to the maps of
another flight of the same site.

The analysis applies the corrections (core/tree_edits, ground_edits, landcover.paint,
surface_edits); this module only reads what it recorded in its summaries and the edit files.
Corrections are stored by longitude and latitude, so copying them to new maps puts each where it
was; after **Apply the corrections** each summary says how many found nothing to correct there.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from avispria.adapters import safe_write
from avispria.app.edits import EDITS_DIR, EditError, EditFile
from avispria.app.paths import provenance_file
from avispria.core.landcover import CLASSES

NAMES = ("trees", "ground", "landcover", "buildings", "roads", "rule", "symptoms")
RECORD = "analysis/corrections.json"
LIMIT_WORDS = {
    "low_m": "ground level ends at {:g} m",
    "raised_m": "trees and buildings from {:g} m",
    "green_threshold": "green from {:g}",
    "flat_spread_m": "smooth below {:g} m",
    "building_min_m2": "smallest building {:g} m²",
}


def _parts(counts: Mapping[str, Any], words: Mapping[str, str]) -> list[str]:
    return [f"{counts[k]} {w}" for k, w in words.items() if counts.get(k)]


def describe(
    canopy: Mapping[str, Any] | None,
    surface: Mapping[str, Any] | None,
    inventory: Mapping[str, Any] | None,
) -> list[str]:
    """One line per kind of correction the last analysis applied (empty: none)."""
    canopy, surface, inventory = canopy or {}, surface or {}, inventory or {}
    lines = []
    trees = ((inventory.get("trees") or {}).get("edits")) or {}
    done = _parts(trees, {"added": "added", "removed": "removed", "moved": "moved"})
    done += _parts(trees, {"changed": "with values entered (height, crown, DBH, species)"})
    done += _parts(trees, {"not_found": "correction(s) found no tree at their place"})
    if done:
        lines.append("Trees: " + ", ".join(done))
    ground = canopy.get("ground_edits") or {}
    if ground:
        done = _parts(ground, {"ground_points": '"ground here" point(s)'})
        if ground.get("not_ground_areas"):
            done.append(
                f'{ground["not_ground_areas"]} "not ground" area(s) '
                f"({ground.get('not_ground_m2', 0):g} m²)"
            )
        lines.append(
            "Ground: "
            + ", ".join(done)
            + f"; it moved {ground.get('largest_change_m', 0):g} m at most"
        )
    cover = surface.get("landcover_edits") or {}
    if cover:
        done = []
        if cover.get("painted_areas"):
            by_class = ", ".join(
                f"{k} {v:g} m²" for k, v in (cover.get("painted_m2") or {}).items()
            )
            done.append(f"{cover['painted_areas']} area(s) painted ({by_class})")
        limits = cover.get("limits") or {}
        if limits:
            done.append(
                "class limits: "
                + ", ".join(LIMIT_WORDS[k].format(v) for k, v in limits.items() if k in LIMIT_WORDS)
            )
        lines.append("Land cover: " + "; ".join(done))
    metrics = surface.get("metrics") or {}
    built = metrics.get("building_edits") or {}
    done = _parts(
        built,
        {
            "drawn": "drawn",
            "removed": "removed",
            "heights": "height(s) measured",
            "roofs": "roof(s) marked green or not",
            "not_found": "correction(s) found no building at their place",
        },
    )
    if done:
        lines.append("Buildings: " + ", ".join(done))
    hand = surface.get("hand_edits") or {}
    if hand.get("roads"):
        lines.append(f"Roads: {hand['roads']} drawn or removed by hand")
    if hand.get("rule"):
        reach = metrics.get("green_space_reach_m", 300)
        small = metrics.get("green_space_min_m2", 5000) / 10_000
        target = metrics.get("canopy_target_pct", 30)
        lines.append(
            f"3-30-300: {hand['rule']} correction(s) to homes and green spaces; tested with "
            f"{target:g}% canopy and {reach:g} m to {small:g} ha of green"
        )
    checked = ((inventory.get("symptoms") or {}).get("checked_by_hand")) or {}
    if checked.get("checked"):
        agree = checked.get("agreement_pct")
        lines.append(
            f"Symptoms: {checked['checked']} crown(s) checked on the ground "
            f"({checked.get('symptoms', 0)} with symptoms, {checked.get('healthy', 0)} healthy, "
            f"{checked.get('unsure', 0)} unsure)"
            + (f"; the colour rules agreed on {agree:g}%" if agree is not None else "")
        )
    return lines


def _read(path: Path) -> dict[str, Any]:
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def files(results: Path) -> dict[str, dict[str, Any]]:
    """The edit files with corrections in them: steps and a SHA-256 of each."""
    out = {}
    for name in NAMES:
        path = results / EDITS_DIR / f"{name}.json"
        try:
            steps = EditFile(results, name).steps
        except EditError:
            steps = []
        if steps:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            out[name] = {"steps": len(steps), "sha256": digest}
    return out


def write(results: Path) -> dict[str, Any] | None:
    """Record the corrections the analysis just applied, next to its results and in the
    provenance; without any, remove an old record."""
    lines = describe(
        _read(results / "canopy" / "canopy_summary.json"),
        _read(results / "analysis" / "surface_summary.json"),
        _read(results / "analysis" / "inventory_summary.json"),
    )
    found = files(results)
    record = (
        {"applied": datetime.now(UTC).isoformat(timespec="seconds"), "files": found, "lines": lines}
        if found or lines
        else None
    )
    path = results / RECORD
    if record is None:
        path.unlink(missing_ok=True)
    else:
        safe_write.write_text(path, json.dumps(record, indent=1))
    prov_path = provenance_file(results.parent)
    prov = _read(prov_path)
    if prov and (record is not None or "corrections" in prov):
        if record is None:
            prov.pop("corrections", None)
        else:
            prov["corrections"] = record
        safe_write.write_text(prov_path, json.dumps(prov, indent=2))
    return record


def lines_of(results: Path) -> list[str]:
    return list(_read(results / RECORD).get("lines") or [])


# ---- one map layer -------------------------------------------------------------------------------


def _feature(geometry: dict[str, Any], **props: Any) -> dict[str, Any]:
    return {"type": "Feature", "geometry": geometry, "properties": props}


def layer(results: Path) -> dict[str, Any]:
    """Every correction as a feature (longitude/latitude): what, the kind and its values."""
    features = []
    for name in NAMES:
        try:
            steps = EditFile(results, name).steps
        except EditError:
            continue
        for n, s in enumerate(steps, start=1):
            values = dict(s.get("values") or {})
            for key in ("height_m", "verdict", "width_m"):
                if key in s:
                    values[key] = s[key]
            if "class" in s:
                values["class"] = CLASSES.get(int(s["class"]), (str(s["class"]),))[0]
            props = {
                "what": name,
                "kind": s.get("kind", ""),
                "step": n,
                "values": json.dumps(values),
            }
            if "ring" in s:
                ring = [*s["ring"], s["ring"][0]]
                features.append(_feature({"type": "Polygon", "coordinates": [ring]}, **props))
            elif "line" in s:
                features.append(_feature({"type": "LineString", "coordinates": s["line"]}, **props))
            elif "lon" in s:
                features.append(
                    _feature({"type": "Point", "coordinates": [s["lon"], s["lat"]]}, **props)
                )
                if "to_lon" in s:
                    move = [[s["lon"], s["lat"]], [s["to_lon"], s["to_lat"]]]
                    features.append(_feature({"type": "LineString", "coordinates": move}, **props))
    return {"type": "FeatureCollection", "features": features}


# ---- carried over to another flight ----------------------------------------------------------


def copy(source: Path, target: Path) -> dict[str, int]:
    """Add the corrections of ``source`` (a results folder) after those of ``target`` (each file
    one change, so Undo takes it back). Returns the steps copied per file."""
    if source.resolve() == target.resolve():
        raise EditError("these are the same maps: choose the maps of another flight")
    copied = {}
    for name in NAMES:
        steps = EditFile(source, name).steps
        if not steps:
            continue
        mine = EditFile(target, name)
        mine.change([*mine.steps, *steps])
        copied[name] = len(steps)
    if not copied:
        raise EditError("those maps have no corrections to copy")
    return copied
