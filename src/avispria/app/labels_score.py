# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""``divi labels score``: Dīvi's automatic analysis scored in the areas a person checked in full
by hand (core/scores.py): the baseline BrODi, Dīvi's own model, must beat, and an accuracy
assessment of the maps for a report or a paper.

What is compared, inside the checked areas (the *reference areas* of the training data):

* **tree tops**: the tops the analysis found (``canopy/crowns.csv``, built structures left out;
  ``canopy/crowns_automatic.csv`` when buildings were corrected, which takes tops away)
  against the trees after the corrections (``analysis/trees.geojson``); heights against those
  measured in the field (entered in the tree editor or from a field table);
* **crowns**, when a file of crowns drawn by hand is given (every crown inside the checked
  areas, drawn in QGIS for example): ``canopy/crowns.geojson`` against it;
* **areas**: the land cover before the corrections (``analysis/landcover_automatic.tif``, kept
  by the analysis when areas were painted or buildings corrected) against the corrected
  ``analysis/landcover.tif``, both as BrODi's categories. Roads are not scored: they are
  outlines, not land cover. The class limits set by hand are part of the rules.

A score is only as good as the checking: everything wrong inside the checked areas must have
been corrected, and the corrections applied (the analysis run after them).
"""

from __future__ import annotations

import csv
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
import shapely
from pyproj import Transformer
from rasterio.features import geometry_mask
from shapely.geometry import box, mapping

from avispria.adapters import safe_write
from avispria.adapters.area_file import area_from_file, read_area_file
from avispria.app import corrections
from avispria.app.canopy_workflow import CANOPY_DIR
from avispria.app.checked_areas import checked_file
from avispria.app.edits import TREES, EditFile
from avispria.app.labels_export import SCORES
from avispria.app.labels_sources import features, to_map_shape
from avispria.app.landcover_edits import LANDCOVER
from avispria.app.surface_workflow import ANALYSIS_DIR, AUTOMATIC_FILE, AUTOMATIC_TOPS
from avispria.core import labels as L
from avispria.core import scores as S
from avispria.core.version import __version__

SCORES_JSON, SCORES_MD = SCORES
FORMAT = 1
BUILDINGS = "buildings"  # the edit file of buildings drawn or removed by hand
Say = Callable[[str, str], None]


class ScoreError(ValueError):
    """Nothing could be scored; the message says why."""


@dataclass
class ScoreOutcome:
    out: Path
    scores: dict[str, Any]
    problems: list[L.Problem]


def _applied(results: Path, names: tuple[str, ...]) -> bool:
    """Whether the last analysis applied these corrections as they are now."""
    try:
        record = json.loads((results / corrections.RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        record = {}
    done = (record.get("files") if isinstance(record, dict) else None) or {}
    now = corrections.files(results)
    return all(now.get(n) == done.get(n) for n in names)


def _inside(area: Any, xy: np.ndarray) -> np.ndarray:
    if len(xy) == 0:
        return np.zeros(0, dtype=bool)
    return np.asarray(shapely.contains_xy(area, xy[:, 0], xy[:, 1]))


def _xy(points: list[tuple[float, float]], to_map: Transformer) -> np.ndarray:
    if not points:
        return np.zeros((0, 2))
    lon, lat = np.array(points, dtype=float).T
    return np.column_stack(to_map.transform(lon, lat))


def _tree_scores(results: Path, area: Any, to_map: Transformer, say: Say) -> dict[str, Any] | None:
    checked = features(results / ANALYSIS_DIR / "trees.geojson")
    if not checked:
        say("warning", "tree tops: not scored: run the tree inventory (Analyse) first")
        return None
    if not _applied(results, (TREES, LANDCOVER, BUILDINGS)):  # buildings take tops away
        say("error", "tree tops: not scored: the trees or buildings were corrected after the "
            "last analysis: apply the corrections first")  # fmt: skip
        return None
    found_file = results / CANOPY_DIR / AUTOMATIC_TOPS  # kept when buildings were corrected
    if not found_file.is_file():
        found_file = results / CANOPY_DIR / "crowns.csv"
    try:
        with found_file.open(newline="", encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f) if r.get("structure") != "True"]
    except OSError:
        rows = []
    truth = _xy([tuple(f["geometry"]["coordinates"][:2]) for f in checked], to_map)
    found = _xy([(float(r["lon"]), float(r["lat"])) for r in rows], to_map)
    count, counted = S.count_points(truth, _inside(area, truth), found, _inside(area, found))
    errors = [
        float(rows[j]["height_m"]) - float(checked[i]["properties"]["height_m"])
        for i, j in counted
        if (checked[i].get("properties") or {}).get("height_measured")
    ]
    places = [
        (float(s[a]), float(s[b]))
        for s in EditFile(results, TREES).steps
        for a, b in (("lon", "lat"), ("to_lon", "to_lat"))
        if s.get(a) is not None
    ]
    if not _inside(area, _xy(places, to_map)).any():
        say("warning", "no tree was corrected in the checked areas: the tree score says only "
            "that, if you checked every tree there")  # fmt: skip
    heights = None
    if errors:
        heights = {"n": len(errors), "mae_m": round(float(np.mean(np.abs(errors))), 2),
                   "bias_m": round(float(np.mean(errors)), 2)}  # fmt: skip
    return count.record() | {"match_m": S.MATCH_M, "heights": heights}


def _crown_scores(results: Path, area: Any, to_map: Transformer, drawn_file: Path | None,
                  say: Say) -> dict[str, Any] | None:  # fmt: skip
    if drawn_file is None:
        return None
    drawn = [to_map_shape(mapping(p), to_map) for p in read_area_file(drawn_file).polygons]
    found = [
        to_map_shape(f["geometry"], to_map)
        for f in features(results / "canopy" / "crowns.geojson")
        if not (f.get("properties") or {}).get("structure")
    ]
    drawn_in = np.array([area.contains(s.centroid) for s in drawn], dtype=bool)
    if not drawn_in.any():
        say("error", "crowns: not scored: none of the crowns drawn lies in the checked areas")
        return None
    found_in = np.array([area.contains(s.centroid) for s in found], dtype=bool)
    count, ious = S.count_outlines(drawn, drawn_in, found, found_in)
    mean = round(float(np.mean(ious)), 3) if ious else None
    return count.record() | {"min_iou": S.MIN_IOU, "mean_iou": mean}


def _area_scores(results: Path, area: Any, to_map: Transformer, say: Say) -> dict[str, Any] | None:
    final = results / ANALYSIS_DIR / "landcover.tif"
    if not _applied(results, (LANDCOVER, BUILDINGS)):
        say("error", "areas: not scored: the land cover or buildings were corrected after the "
            "last analysis: apply the corrections first")  # fmt: skip
        return None
    painted = [s for s in EditFile(results, LANDCOVER).steps if s.get("kind") == "paint"]
    automatic = results / ANALYSIS_DIR / AUTOMATIC_FILE
    if not automatic.is_file():
        if painted or EditFile(results, BUILDINGS).steps:
            say("error", "areas: not scored: run the analysis again (Apply the corrections), so "
                "Dīvi keeps the automatic land cover beside the corrected one")  # fmt: skip
            return None
        automatic = final  # nothing corrected: the land cover is the automatic one
    with rasterio.open(final) as src, rasterio.open(automatic) as auto:
        truth, found = src.read(1), auto.read(1)
        grid, cell_m2 = src.transform, abs(src.transform.a * src.transform.e)
    if truth.shape != found.shape:
        say("error", "areas: not scored: the automatic land cover is of other maps: run the "
            "analysis again")  # fmt: skip
        return None
    mask = geometry_mask([mapping(area)], out_shape=truth.shape, transform=grid, invert=True)
    lookup = np.zeros(256, dtype=np.uint8)
    for code, name in L.FROM_LANDCOVER.items():
        lookup[code] = L.BY_NAME[name]
    matrix = S.confusion(lookup[truth[mask]], lookup[found[mask]], max(L.CATEGORIES))
    rings = [shapely.Polygon(_xy([tuple(p) for p in s["ring"]], to_map)) for s in painted]
    if not any(r.is_valid and r.intersects(area) for r in rings):
        say("warning", "no area was painted in the checked areas: the area score says only "
            "that, if you checked every area there")  # fmt: skip
    return S.area_scores(matrix, L.CATEGORIES, cell_m2)


def score_rules(
    results: Path, out: Path, *, reference: Path | None = None, crowns: Path | None = None
) -> ScoreOutcome:
    """Score the automatic analysis of ``results`` in the areas of ``reference`` (default: the
    blocks kept with the maps); the scores go to ``out`` (``scores.json``, and ``scores.md``
    as tables)."""
    reference = reference or checked_file(results)
    if reference is None:
        raise ScoreError(
            "no checked areas: give the file of the blocks you checked in full (Analyse, "
            "'Areas you check in full', or divi labels areas)"
        )
    cover = results / ANALYSIS_DIR / "landcover.tif"
    if not cover.is_file():
        raise ScoreError("no land cover: run the analyses first")
    with rasterio.open(cover) as src:
        crs, bounds = src.crs, src.bounds
    to_map = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    checked, _ = area_from_file(reference)
    area = to_map_shape(mapping(checked), to_map).intersection(box(*bounds))
    if area.is_empty or area.area == 0:
        raise ScoreError("the checked areas do not lie on these maps")
    problems: list[L.Problem] = []

    def say(level: str, text: str) -> None:
        problems.append(L.Problem(level, text))

    record: dict[str, Any] = {
        "format": FORMAT,
        "made_with": f"Dīvi {__version__}",
        "scored": datetime.now(UTC).isoformat(timespec="seconds"),
        "reference": reference.name,
        "reference_ha": round(area.area / 10_000, 2),
        "trees": _tree_scores(results, area, to_map, say),
        "crowns": _crown_scores(results, area, to_map, crowns, say),
        "areas": _area_scores(results, area, to_map, say),
    }
    record["notes"] = [asdict(p) for p in problems]
    out.mkdir(parents=True, exist_ok=True)
    safe_write.write_text(out / SCORES_JSON, json.dumps(record, indent=1))
    notes = [f"- {p.level}: {p.text}" for p in problems]
    text = S.as_markdown(record) + ("\n" + "\n".join(notes) + "\n" if notes else "")
    safe_write.write_text(out / SCORES_MD, text)
    return ScoreOutcome(out, record, problems)


def summary(scores: dict[str, Any]) -> list[str]:
    """A few lines of the scores, for the screen."""
    lines = []
    for key, name in (("trees", "Tree tops"), ("crowns", "Crowns")):
        c = scores.get(key)
        if c:
            f1 = "-" if c["f1"] is None else f"{c['f1']:.2f}"
            lines.append(f"{name}: F1 {f1} ({c['tp']} right, {c['fp']} wrong, {c['fn']} missed)")
    areas = scores.get("areas")
    if areas:
        lines.append(
            f"Areas: {areas['overall'] * 100:.1f}% right, mean IoU {areas['mean_iou']:.2f}"
        )
    return lines
