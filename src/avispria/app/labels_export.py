# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Training data for BrODi from one project's maps (``divi labels export``; the label format is
in core/labels.py).

The orthophoto is cut into tiles of 512 x 512 pixels at 10 cm (51.2 m a side). For each tile:

* ``images/<site>_rRRR_cCCC.jpg``: the colours (JPEG, quality 95, full colour resolution);
* ``height/....png``: the canopy height model (height above the ground, Dīvi's corrected one)
  in centimetres, 65535 where it is not known; it is made on a 50 cm grid, so ``divi.height_gsd_m``
  says so;
* ``semantic/....png``: the land cover as BrODi's categories (roads from the road outlines over
  paved or bare ground), 0 where nothing is said;
* in ``train.json``, ``val.json`` or ``test.json``: its trees (crown outline and top) and
  buildings, with the values Dīvi measured.

Labels come from Dīvi's analyses with every correction made in its editors: a tree added, moved
or given values by hand is ``source: hand``, the rest ``source: rule`` (good, but not checked).
Tiles whose centre lies in a *reference area* (a file of the areas a person checked in full in
Dīvi's editors, the field set) are the test split, all their labels ``hand``, never trained on.
Nothing leaves the computer: sharing is the user's choice, and a tile's licence says whether it
may be shared for training BrODi, a paid model.
"""

from __future__ import annotations

import json
import math
import shutil
from collections.abc import Callable, Sequence
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
import shapely
from PIL import Image
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.transform import Affine
from rasterio.windows import from_bounds
from shapely.geometry import box, mapping
from shapely.strtree import STRtree

from avispria.adapters import overviews
from avispria.adapters.area_file import area_from_file
from avispria.adapters.safe_write import saving
from avispria.app.edits import EditFile
from avispria.app.figure import LAYERS
from avispria.app.labels_sources import (
    CHM_GSD_M,
    buildings,
    features,
    to_map_shape,
    trees,
)
from avispria.app.landcover_edits import LANDCOVER
from avispria.core import labels as L
from avispria.core.version import __version__

LABELS_DIR = "brodi_labels"
MIN_VALID = 0.5  # tiles with less of the orthophoto than this are left out
PARTS = ("images", "height", "semantic")
SCORES = ("scores.json", "scores.md")  # app/labels_score.py, written beside the labels


class LabelsError(ValueError):
    """The training data could not be written; the message says why."""


@dataclass
class LabelsOutcome:
    out: Path
    tiles: dict[str, int]
    things: dict[str, dict[str, int]]  # category: {source: count}
    problems: list[L.Problem]


def _rings(geometry: Any, left: float, top: float) -> list[list[float]]:
    """Outer rings of a clipped geometry as tile pixels (holes are dropped: COCO polygons have
    none; a crown or roof with a hole is rare)."""
    polygons = getattr(geometry, "geoms", [geometry])
    rings = []
    for polygon in polygons:
        if polygon.geom_type != "Polygon" or polygon.is_empty:
            continue
        coords = np.asarray(polygon.exterior.coords)[:-1]
        if len(coords) < 3:
            continue
        px = np.round((coords[:, 0] - left) / L.GSD_M, 1)
        py = np.round((top - coords[:, 1]) / L.GSD_M, 1)
        rings.append([float(v) for pair in zip(px, py, strict=True) for v in pair])
    return rings


def _read(src: Any, bounds: tuple[float, float, float, float], bands: Sequence[int],
          resampling: Resampling, fill: float) -> np.ndarray:  # fmt: skip
    window = from_bounds(*bounds, transform=src.transform)
    return np.asarray(
        src.read(
            list(bands),
            window=window,
            out_shape=(len(bands), L.TILE_PX, L.TILE_PX),
            boundless=True,
            fill_value=fill,
            resampling=resampling,
        )
    )


def inside(bounds: tuple[float, float, float, float],
           within: tuple[float, float, float, float]) -> np.ndarray:  # fmt: skip
    """The tile's pixels whose centres lie within ``within`` (the orthophoto's bounds)."""
    left, _, _, top = bounds
    centres = (np.arange(L.TILE_PX) + 0.5) * L.GSD_M
    xs, ys = left + centres, top - centres
    cols = (xs >= within[0]) & (xs <= within[2])
    rows = (ys >= within[1]) & (ys <= within[3])
    return rows[:, None] & cols[None, :]


def _semantic(cover: np.ndarray, road: np.ndarray, valid: np.ndarray) -> np.ndarray:
    lookup = np.zeros(256, dtype=np.uint8)
    for code, name in L.FROM_LANDCOVER.items():
        lookup[code] = L.BY_NAME[name]
    out: np.ndarray = lookup[np.clip(cover, 0, 255).astype(np.uint8)]
    ground = (out == L.BY_NAME["paved"]) | (out == L.BY_NAME["bare soil"])
    out[road & ground] = L.BY_NAME["road"]
    out[~valid] = L.VOID
    return out


def _height(chm: np.ndarray, valid: np.ndarray) -> np.ndarray:
    cm = np.where(np.isfinite(chm), np.clip(np.round(chm / L.HEIGHT_SCALE_M), 0, 65534), 65535)
    out = cm.astype(np.uint16)
    out[~valid] = L.HEIGHT_NONE
    return out


def _save(image: Image.Image, path: Path, kind: str, **options: Any) -> None:
    with saving(path) as part:
        image.save(part, format=kind, **options)


def _clean(out: Path) -> None:
    """An earlier export in ``out`` is replaced; a folder holding anything else is not used."""
    if not out.exists():
        return
    known = {*PARTS, *(f"{s}.json" for s in L.SPLITS), "README.txt", *SCORES}  # scores stay
    others = [p.name for p in out.iterdir() if p.name not in known]
    if others:
        raise LabelsError(
            f"{out} holds other files ({', '.join(sorted(others)[:3])}): choose an empty folder"
        )
    for part in PARTS:
        shutil.rmtree(out / part, ignore_errors=True)
    for split in L.SPLITS:
        (out / f"{split}.json").unlink(missing_ok=True)


def export_labels(
    results: Path,
    out: Path,
    *,
    site: str,
    licence: str = "private",
    reference: Path | None = None,
    progress: Callable[[str], None] | None = None,
) -> LabelsOutcome:
    """Write the training data of the maps in ``results`` to ``out`` (see the module text)."""
    if licence not in L.LICENCES:
        raise LabelsError(f"unknown licence {licence!r}; choose {', '.join(L.LICENCES)}")
    ortho = results / LAYERS["orthophoto"].source
    if not ortho.is_file():
        raise LabelsError("no orthophoto: make the maps first")
    chm, cover = results / LAYERS["chm"].source, results / LAYERS["landcover"].source
    if not chm.is_file() or not cover.is_file():
        raise LabelsError("no canopy height or land cover: run the analyses first")
    site = "".join(c if c.isalnum() or c in "-_" else "_" for c in site)[:40] or "site"
    with rasterio.open(ortho) as src:
        crs, (left0, bottom0, right0, top0) = src.crs, src.bounds
        bands = (1, 2, 3, 4) if src.count >= 4 else (1, 2, 3)
    if crs is None or not crs.is_projected:
        raise LabelsError("the orthophoto has no map projection in metres")
    to_map = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    things = trees(results, to_map) + buildings(results, to_map)
    index = STRtree([t.shape for t in things]) if things else None
    roads = [
        to_map_shape(f["geometry"], to_map)
        for f in features(results / "analysis" / "roads.geojson")
    ]
    hand_areas = []
    for step in EditFile(results, LANDCOVER).steps:
        if step.get("kind") == "paint" and len(step.get("ring") or []) >= 3:
            hand_areas.append(shapely.Polygon([to_map.transform(a, b) for a, b in step["ring"]]))
    checked = None
    if reference is not None:
        area, _ = area_from_file(reference)
        checked = to_map_shape(mapping(area), to_map)
    _clean(out)
    for part in PARTS:
        (out / part).mkdir(parents=True, exist_ok=True)
    side = L.TILE_PX * L.GSD_M
    cols, rows = math.ceil((right0 - left0) / side), math.ceil((top0 - bottom0) / side)
    sets: dict[str, dict[str, Any]] = {s: _dataset(site) for s in L.SPLITS}
    counts: dict[str, dict[str, int]] = {"tree": {}, "building": {}}
    next_image, next_note = 1, 1
    stack = ExitStack()
    for path in (ortho, cover, chm):
        overviews.forget(path)  # reduced copies of an earlier map would be read instead
    src_ortho, src_cover, src_chm = (
        stack.enter_context(rasterio.open(path)) for path in (ortho, cover, chm)
    )
    with stack:
        for row in range(rows):
            if progress is not None:
                progress(f"tiles: row {row + 1} of {rows}")
            for col in range(cols):
                left, top = left0 + col * side, top0 - row * side
                bounds = (left, top - side, left + side, top)
                rgba = _read(src_ortho, bounds, bands, Resampling.average, 0)
                valid = inside(bounds, (left0, bottom0, right0, top0))
                if len(bands) == 4:  # ODM's orthophotos say where there is a picture
                    valid &= rgba[3] > 0
                if valid.mean() < MIN_VALID:
                    continue
                tile = box(*bounds)
                test = checked is not None and checked.contains(tile.centroid)
                split = L.split_of(row, col, test)
                name = f"{site}_r{row:03d}_c{col:03d}"
                grid = Affine(L.GSD_M, 0.0, left, 0.0, -L.GSD_M, top)
                road = np.zeros(valid.shape, dtype=bool)
                near = [r for r in roads if r.intersects(tile)]
                if near:
                    road = rasterize([(r, 1) for r in near], out_shape=valid.shape,
                                 transform=grid, dtype="uint8") > 0  # fmt: skip
                classes = _semantic(
                    _read(src_cover, bounds, (1,), Resampling.nearest, 0)[0], road, valid
                )
                height = _height(
                    _read(src_chm, bounds, (1,), Resampling.bilinear, np.nan)[0], valid
                )
                hand = 0.0
                if hand_areas:
                    covered = [a for a in hand_areas if a.intersects(tile)]
                    if covered:
                        mask = rasterize([(a, 1) for a in covered], out_shape=valid.shape,
                                     transform=grid, dtype="uint8") > 0  # fmt: skip
                        hand = float((mask & valid).sum() / max(valid.sum(), 1))
                rgb = np.where(valid, rgba[:3], 0).astype(np.uint8).transpose(1, 2, 0)
                _save(Image.fromarray(rgb), out / "images" / f"{name}.jpg", "JPEG",
                  quality=95, subsampling=0)  # fmt: skip
                _save(Image.fromarray(height), out / "height" / f"{name}.png", "PNG")
                _save(Image.fromarray(classes), out / "semantic" / f"{name}.png", "PNG")
                labelled = list(L.FROM_RULES)
                sets[split]["images"].append(
                    {
                        "id": next_image,
                        "file_name": f"images/{name}.jpg",
                        "width": L.TILE_PX,
                        "height": L.TILE_PX,
                        "license": list(L.LICENCES).index(licence) + 1,
                        "divi": {
                            "site": site,
                            "row": row,
                            "col": col,
                            "crs": crs.to_string(),
                            "transform": [grid.a, grid.b, grid.c, grid.d, grid.e, grid.f],
                            "gsd_m": L.GSD_M,
                            "height": f"height/{name}.png",
                            "height_scale_m": L.HEIGHT_SCALE_M,
                            "height_gsd_m": CHM_GSD_M,
                            "semantic": f"semantic/{name}.png",
                            "semantic_hand_pct": round(hand * 100, 1),
                            "labelled": labelled,
                            "checked": labelled if test else [],
                            "licence": licence,
                            "split": split,
                        },
                    }
                )
                for k in index.query(tile, predicate="intersects") if index is not None else []:
                    thing = things[int(k)]
                    part = thing.shape.intersection(tile)
                    rings = _rings(part, left, top)
                    if not rings:
                        continue
                    source = "hand" if test else thing.source
                    note: dict[str, Any] = {
                        "id": next_note,
                        "image_id": next_image,
                        "category_id": L.BY_NAME[thing.category],
                        "segmentation": rings,
                        "area": round(sum(L.ring_area(r) for r in rings), 1),
                        "bbox": [round(v, 1) for v in L.bbox(rings)],
                        "iscrowd": 0,
                        "divi": {
                            "source": source,
                            "cut": not tile.contains(thing.shape),
                            **thing.values,
                        },
                    }
                    if thing.category == "tree":
                        tx, ty = thing.top or (thing.shape.centroid.x, thing.shape.centroid.y)
                        on_tile = left <= tx < left + side and top - side < ty <= top
                        px, py = round((tx - left) / L.GSD_M, 1), round((top - ty) / L.GSD_M, 1)
                        note |= {
                            "keypoints": [px, py, 2] if on_tile else [0, 0, 0],
                            "num_keypoints": 1 if on_tile else 0,
                        }
                    sets[split]["annotations"].append(note)
                    bucket = counts[thing.category]
                    bucket[source] = bucket.get(source, 0) + 1
                    next_note += 1
                next_image += 1
    for split, data in sets.items():
        with saving(out / f"{split}.json") as written:
            written.write_text(json.dumps(data), encoding="utf-8")
    problems = L.check(sets)
    tiles = {s: len(d["images"]) for s, d in sets.items()}
    _readme(out, site, licence, tiles, counts, problems)
    return LabelsOutcome(out, tiles, counts, problems)


def _dataset(site: str) -> dict[str, Any]:
    return {
        "info": {
            "description": f"Dīvi training labels for BrODi: {site}",
            "version": str(L.FORMAT),
            "date_created": datetime.now(UTC).isoformat(timespec="seconds"),
            "divi": {"format": L.FORMAT, "made_with": f"Dīvi {__version__}"},
        },
        "licenses": [
            {"id": n, "name": text, "url": ""} for n, text in enumerate(L.LICENCES.values(), 1)
        ],
        "categories": L.categories(),
        "images": [],
        "annotations": [],
    }


def _readme(out: Path, site: str, licence: str, tiles: dict[str, int],
            counts: dict[str, dict[str, int]], problems: Sequence[L.Problem]) -> None:  # fmt: skip
    lines = [
        f"Dīvi training labels for BrODi: {site}",
        "",
        f"Licence: {L.LICENCES[licence]}",
        "Tiles: " + ", ".join(f"{n} {s}" for s, n in tiles.items()),
        *(
            f"{name.capitalize()} outlines: "
            + (", ".join(f"{n} {src}" for src, n in sorted(found.items())) or "none")
            for name, found in counts.items()
        ),
        "",
        "Format: COCO JSON (train.json, val.json, test.json) with a 'divi' object on each image",
        "and annotation; heights in height/ (centimetres, 16-bit PNG), areas in semantic/",
        "(BrODi category ids, 0 = nothing said). See Dīvi's docs: field/brodi-labels.",
        *(["", "Checks:"] if problems else []),
        *(f"  {p.level}: {p.text}" for p in problems),
    ]
    with saving(out / "README.txt") as part:
        part.write_text("\n".join(lines) + "\n", encoding="utf-8")
