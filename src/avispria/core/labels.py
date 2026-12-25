# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Training labels for BrODi, Dīvi's own model: what they hold and the checks they pass (pure
logic; the files are written by app/labels_export.py).

**One label format: COCO JSON** with a small Dīvi profile, read by any COCO tool (CVAT, Label
Studio, QGIS plug-ins, pycocotools). One ``divi`` object on each image and annotation adds what
plain COCO cannot hold, and nothing else is changed:

* on an image (a tile of 512 x 512 pixels at 10 cm): where it lies (``crs``, ``transform``,
  ``gsd_m``), its height above the ground (``height``: a 16-bit PNG in centimetres) and its areas
  (``semantic``: an 8-bit PNG of category ids, 0 where nothing is said), which classes it is
  labelled for (``labelled``: a missing tree in a tile not labelled for trees is not "no tree
  here"), which a person checked in full (``checked``), its ``licence`` and its ``split``;
* on an annotation: ``source`` (``rule``: Dīvi's analyses; ``hand``: drawn, moved or checked by
  a person) and the values Dīvi measured (height, crown diameter, species when known).

Trees and buildings are things (``isthing: 1``): one annotation each, with its outline; a tree
also has its top as a keypoint. Roads, water, grass and the other areas are stuff (``isthing:
0``), only in the ``semantic`` PNG, as COCO panoptic keeps them.

The test tiles (``split: test``) are the areas a person checked by hand: they decide whether a
model is good enough and are never trained on. A tile's licence says who may use it; BrODi is a
paid model, so only tiles whose licence allows commercial use may be shared for its training.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FORMAT = 1
TILE_PX = 512
GSD_M = 0.10
HEIGHT_SCALE_M = 0.01  # the height PNG holds centimetres
HEIGHT_NONE = 65535  # no height known there
VOID = 0  # semantic PNG: nothing said here

# BrODi's categories: ids never change (new ones are added at the end)
THINGS = {1: "tree", 2: "building"}
STUFF = {
    3: "road",
    4: "paved",
    5: "water",
    6: "cropland",
    7: "grass",
    8: "shrub",
    9: "bare soil",
    10: "green roof",
    11: "other tall",
}
CATEGORIES = {**THINGS, **STUFF}
BY_NAME = {name: cid for cid, name in CATEGORIES.items()}
SUPER = {
    "tree": "vegetation",
    "building": "built",
    "road": "built",
    "paved": "built",
    "water": "water",
    "cropland": "vegetation",
    "grass": "vegetation",
    "shrub": "vegetation",
    "bare soil": "ground",
    "green roof": "vegetation",
    "other tall": "other",
}
# Dīvi's land-cover codes (core/landcover.py) as BrODi categories; codes not here say nothing.
# Dīvi does not tell crops from grass, so cropland is never labelled from its rules.
FROM_LANDCOVER = {1: "paved", 2: "bare soil", 3: "grass", 4: "water", 6: "shrub", 7: "tree",
                  8: "building", 9: "green roof", 10: "other tall"}  # fmt: skip
FROM_RULES = ("tree", "building", "road", "paved", "water", "grass", "shrub", "bare soil",
              "green roof", "other tall")  # fmt: skip
SPLITS = ("train", "val", "test")
VAL_BLOCK = 4  # tiles per side of a block kept together for validation
VAL_EVERY = 10  # one block in this many is for validation
SOURCES = ("rule", "hand")
LICENCES = {
    "private": "Private: for the owner's own use, not to be shared",
    "brodi": "Shared with Dīvi for training BrODi (commercial use allowed)",
    "cc-by-4.0": "Creative Commons Attribution 4.0 (CC BY 4.0)",
}
SHAREABLE = ("brodi", "cc-by-4.0")  # licences that allow BrODi, a paid model, to be trained on


def categories() -> list[dict[str, Any]]:
    """COCO's category list: things first (trees with their top as a keypoint)."""
    found = []
    for cid, name in CATEGORIES.items():
        entry: dict[str, Any] = {
            "id": cid,
            "name": name,
            "supercategory": SUPER[name],
            "isthing": 1 if cid in THINGS else 0,
        }
        if name == "tree":
            entry |= {"keypoints": ["top"], "skeleton": []}
        found.append(entry)
    return found


def split_of(row: int, col: int, test: bool) -> str:
    """Test for a tile a person checked; else validation for one block of tiles in ten (kept
    together, so a tree is not seen in training next door), else training."""
    if test:
        return "test"
    block = row // VAL_BLOCK + col // VAL_BLOCK
    return "val" if block % VAL_EVERY == VAL_EVERY // 2 else "train"


def block_tiles(
    bounds: tuple[float, float, float, float], side: float
) -> list[tuple[float, float]]:
    """Whole tiles of ``side`` metres spread over a checked block ``(minx, miny, maxx, maxy)``:
    their (left, top) corners. As many tiles each way as fit with at most a quarter of a tile
    overlapping the next, evenly spaced from edge to edge (a 150 m block gets 3 x 3, overlapping
    by 1.8 m; one tile is centred). A block narrower than a tile gets none: the test tiles hold
    only what a person checked."""
    minx, miny, maxx, maxy = bounds

    def starts(low: float, high: float) -> list[float]:
        extent = high - low
        if extent < side:
            return []
        n = 1 + math.floor((extent - side) / (0.75 * side) + 1e-9)
        if n == 1:
            return [low + (extent - side) / 2]
        step = (extent - side) / (n - 1)
        return [low + k * step for k in range(n)]

    lefts = starts(minx, maxx)
    bottoms = starts(miny, maxy)
    return [(left, bottom + side) for bottom in reversed(bottoms) for left in lefts]


def bbox(rings: Sequence[Sequence[float]]) -> list[float]:
    """[x, y, width, height] around flat rings [x1, y1, x2, y2, ...]."""
    xs = [v for ring in rings for v in ring[0::2]]
    ys = [v for ring in rings for v in ring[1::2]]
    return [min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)]


def ring_area(ring: Sequence[float]) -> float:
    xs, ys = ring[0::2], ring[1::2]
    n = len(xs)
    return abs(sum(xs[i] * ys[(i + 1) % n] - xs[(i + 1) % n] * ys[i] for i in range(n))) / 2


@dataclass(frozen=True)
class Problem:
    level: str  # "error" stops a dataset being used; "warning" asks for a look
    text: str


def check(datasets: Mapping[str, Mapping[str, Any]]) -> list[Problem]:
    """What is wrong with the label files of one export (``train``, ``val``, ``test``)."""
    problems: list[Problem] = []

    def say(level: str, text: str) -> None:
        problems.append(Problem(level, text))

    seen: dict[str, str] = {}
    for split, data in datasets.items():
        cats = {c["id"]: c for c in data.get("categories", [])}
        if {k: v["name"] for k, v in cats.items()} != CATEGORIES:
            say("error", f"{split}: the categories are not BrODi's")
        images = {}
        for image in data.get("images", []):
            info = image.get("divi") or {}
            name = image.get("file_name", "?")
            images[image.get("id")] = (image, info)
            if info.get("split") != split:
                say("error", f"{name}: in {split}.json but marked {info.get('split')}")
            if name in seen and seen[name] != split:
                say("error", f"{name}: in both {seen[name]} and {split}")
            seen[name] = split
            if info.get("licence") not in LICENCES:
                say("error", f"{name}: unknown licence {info.get('licence')!r}")
            for field in ("crs", "transform", "gsd_m", "labelled"):
                if field not in info:
                    say("error", f"{name}: no divi.{field}")
            unknown = set(info.get("labelled", [])) - set(BY_NAME)
            if unknown:
                say("error", f"{name}: labelled for unknown classes {sorted(unknown)}")
        for note in data.get("annotations", []):
            found = images.get(note.get("image_id"))
            if found is None:
                say("error", f"annotation {note.get('id')}: no image {note.get('image_id')}")
                continue
            image, info = found
            cat = cats.get(note.get("category_id"))
            if cat is None or not cat.get("isthing"):
                say("error", f"annotation {note.get('id')}: not a tree or a building")
                continue
            if cat["name"] not in info.get("labelled", []):
                say("error", f"annotation {note.get('id')}: {cat['name']} in a tile not "
                    f"labelled for it")  # fmt: skip
            if (note.get("divi") or {}).get("source") not in SOURCES:
                say("error", f"annotation {note.get('id')}: no source (rule or hand)")
            w, h = image.get("width", TILE_PX), image.get("height", TILE_PX)
            for ring in note.get("segmentation") or []:
                if len(ring) < 6 or any(not -0.5 <= v <= (w if k % 2 == 0 else h) + 0.5
                                        for k, v in enumerate(ring)):  # fmt: skip
                    say("error", f"annotation {note.get('id')}: an outline leaves its tile")
                    break
            keys = note.get("keypoints") or []
            if keys and not (0 <= keys[0] <= w and 0 <= keys[1] <= h):
                say("error", f"annotation {note.get('id')}: its tree top is off its tile")
    if not datasets.get("test", {}).get("images"):
        say("warning", "no test tiles: mark the areas you checked by hand (the field set)")
    private = sum(
        1
        for data in datasets.values()
        for image in data.get("images", [])
        if (image.get("divi") or {}).get("licence") not in SHAREABLE
    )
    if private:
        say("warning", f"{private} tile(s) are private: fine for your own use, not to share "
            "for BrODi's training")  # fmt: skip
    return problems
