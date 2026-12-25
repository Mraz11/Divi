# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""BrODi's labels: categories, splits and the checks a label file must pass."""

from __future__ import annotations

import copy
import itertools
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from avispria.core import labels as L


def tile(split: str = "train", **divi: Any) -> dict[str, Any]:
    info = {
        "crs": "EPSG:32646",
        "transform": [0.1, 0, 0, 0, -0.1, 0],
        "gsd_m": 0.1,
        "labelled": list(L.FROM_RULES),
        "licence": "brodi",
        "split": split,
    } | divi
    return {"id": 1, "file_name": f"images/{split}.jpg", "width": 512, "height": 512,
            "divi": info}  # fmt: skip


def tree(**changes: Any) -> dict[str, Any]:
    return {
        "id": 1,
        "image_id": 1,
        "category_id": 1,
        "segmentation": [[10, 10, 50, 10, 50, 50, 10, 50]],
        "keypoints": [30, 30, 2],
        "divi": {"source": "rule"},
    } | changes


def dataset(split: str, images: list[Any], notes: list[Any]) -> dict[str, Any]:
    return {"categories": L.categories(), "images": images, "annotations": notes}


def test_the_categories_and_their_ids_stay() -> None:
    cats = {c["name"]: c for c in L.categories()}
    assert cats["tree"]["id"] == 1 and cats["tree"]["isthing"] == 1
    assert cats["tree"]["keypoints"] == ["top"]
    assert cats["water"]["isthing"] == 0 and cats["water"]["supercategory"] == "water"
    assert set(L.FROM_LANDCOVER.values()) <= set(L.BY_NAME)
    assert "cropland" not in L.FROM_RULES  # Dīvi's rules do not tell crops from grass
    assert set(L.SHAREABLE) <= set(L.LICENCES)


def test_tiles_are_split_in_blocks() -> None:
    splits = [L.split_of(r, c, False) for r in range(40) for c in range(40)]
    share = splits.count("val") / len(splits)
    assert 0.05 < share < 0.15 and "test" not in splits
    assert L.split_of(0, 0, True) == "test"
    # neighbours within a block share their split
    assert L.split_of(8, 8, False) == L.split_of(11, 11, False)
    assert L.bbox([[0, 0, 4, 0, 4, 2]]) == [0, 0, 4, 2]
    assert L.ring_area([0, 0, 4, 0, 4, 2, 0, 2]) == 8


def test_a_good_export_passes() -> None:
    sets = {
        "train": dataset("train", [tile()], [tree()]),
        "test": dataset("test", [tile("test")], []),
    }
    assert L.check(sets) == []


def test_what_is_wrong_is_said() -> None:
    good = {"train": dataset("train", [tile()], [tree()])}
    texts = [p.text for p in L.check(good)]
    assert texts == ["no test tiles: mark the areas you checked by hand (the field set)"]

    def problems(sets: dict[str, Any]) -> str:
        return " | ".join(p.text for p in L.check(sets) if p.level == "error")

    bad = copy.deepcopy(good)
    bad["train"]["categories"] = bad["train"]["categories"][:3]
    assert "the categories are not BrODi's" in problems(bad)
    assert "marked val" in problems({"train": dataset("t", [tile("val")], [])})
    moved = tile("val") | {"file_name": "images/train.jpg"}
    twice = {"train": dataset("t", [tile()], []), "val": dataset("v", [moved], [])}
    assert "in both train and val" in problems(twice)
    assert "unknown licence" in problems({"train": dataset("t", [tile(licence="mine")], [])})
    missing = tile()
    del missing["divi"]["crs"]
    assert "no divi.crs" in problems({"train": dataset("t", [missing], [])})
    assert "unknown classes ['cars']" in problems(
        {"train": dataset("t", [tile(labelled=["cars"])], [])}
    )
    assert "no image 7" in problems({"train": dataset("t", [tile()], [tree(image_id=7)])})
    assert "not a tree or a building" in problems(
        {"train": dataset("t", [tile()], [tree(category_id=5)])}
    )
    assert "in a tile not labelled for it" in problems(
        {"train": dataset("t", [tile(labelled=["building"])], [tree()])}
    )
    assert "no source" in problems({"train": dataset("t", [tile()], [tree(divi={})])})
    off = tree(segmentation=[[10, 10, 600, 10, 600, 50]])
    assert "an outline leaves its tile" in problems({"train": dataset("t", [tile()], [off])})
    assert "its tree top is off its tile" in problems(
        {"train": dataset("t", [tile()], [tree(keypoints=[700, 30, 2])])}
    )
    private = {"train": dataset("t", [tile(licence="private")], []),
               "test": dataset("s", [tile("test")], [])}  # fmt: skip
    assert [p.text for p in L.check(private)] == [
        "1 tile(s) are private: fine for your own use, not to share for BrODi's training"
    ]


def test_a_checked_block_is_cut_into_whole_tiles_spread_over_it() -> None:
    side = L.TILE_PX * L.GSD_M  # 51.2 m
    tiles = L.block_tiles((1000.0, 2000.0, 1150.0, 2150.0), side)  # the protocol's 150 m block
    assert len(tiles) == 9
    lefts = sorted({left for left, _ in tiles})
    tops = sorted({top for _, top in tiles})
    assert lefts == pytest.approx([1000.0, 1049.4, 1098.8])  # 1.8 m of overlap, no gap
    assert tops == pytest.approx([2051.2, 2100.6, 2150.0])
    (middle,) = L.block_tiles((0.0, 0.0, 55.0, 55.0), side)  # one tile, in the middle
    assert middle == pytest.approx((1.9, 53.1))
    assert L.block_tiles((0.0, 0.0, 40.0, 300.0), side) == []  # narrower than a tile


@given(
    st.floats(min_value=51.2, max_value=600.0),
    st.floats(min_value=51.2, max_value=600.0),
)
def test_block_tiles_stay_inside_and_barely_overlap(width: float, height: float) -> None:
    side = L.TILE_PX * L.GSD_M
    tiles = L.block_tiles((0.0, 0.0, width, height), side)
    assert tiles
    for left, top in tiles:
        assert left >= -1e-6 and left + side <= width + 1e-6
        assert top <= height + 1e-6 and top - side >= -1e-6
    lefts = sorted({round(left, 6) for left, _ in tiles})
    steps = [b - a for a, b in itertools.pairwise(lefts)]
    assert all(step >= 0.75 * side - 1e-6 for step in steps)  # at most a quarter overlaps
