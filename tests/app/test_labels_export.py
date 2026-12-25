# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Training data for BrODi from a project's maps."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import rasterio
from PIL import Image
from pyproj import Transformer
from typer.testing import CliRunner

from avispria.app.cli import app
from avispria.app.labels_export import LabelsError, export_labels
from avispria.app.labels_sources import results_of
from avispria.app.surface_workflow import run_analysis
from avispria.core import labels as L
from forestscene import CRS, GRID, area_file, scene

runner = CliRunner()
TO_LL = Transformer.from_crs(CRS, "EPSG:4326", always_xy=True)


def lonlat(row: float, col: float) -> list[float]:
    return list(TO_LL.transform(*(GRID * (col, row))))


@pytest.fixture(scope="module")
def analysed(tmp_path_factory: pytest.TempPathFactory) -> Path:
    tmp = tmp_path_factory.mktemp("forest")
    root, _ = scene(tmp)
    run_analysis(root, "forest")
    return root


def test_the_maps_become_tiles_with_their_labels(analysed: Path, tmp_path: Path) -> None:
    trees = json.loads((analysed / "analysis" / "trees.geojson").read_text("utf-8"))
    trees["features"].append(  # a tree a person added, with no crown of its own
        {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": lonlat(180, 180)},
            "properties": {"id": 100_000, "source": "added", "height_m": 6.0, "diameter_m": 4.0},
        }
    )
    (analysed / "analysis" / "trees.geojson").write_text(json.dumps(trees), "utf-8")
    road = [lonlat(r, c) for r, c in ((0, 5), (0, 15), (199, 15), (199, 5), (0, 5))]
    (analysed / "analysis" / "roads.geojson").write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "geometry": {"type": "Polygon", "coordinates": [road]},
                        "properties": {},
                    }
                ],
            }
        ),
        "utf-8",
    )
    paint = [lonlat(r, c) for r, c in ((0, 0), (0, 40), (40, 40), (40, 0))]
    (analysed / "edits").mkdir(exist_ok=True)
    (analysed / "edits" / "landcover.json").write_text(
        json.dumps({"steps": [{"kind": "paint", "class": 3, "ring": paint}]}), "utf-8"
    )
    out = tmp_path / "labels"
    said: list[str] = []
    done = export_labels(analysed, out, site="my site!", progress=said.append)
    assert done.tiles == {"train": 4, "val": 0, "test": 0} and said[-1] == "tiles: row 2 of 2"
    assert done.things["tree"]["hand"] == 1 and done.things["tree"]["rule"] >= 9
    data = json.loads((out / "train.json").read_text("utf-8"))
    first = data["images"][0]
    assert first["file_name"] == "images/my_site__r000_c000.jpg"
    info = first["divi"]
    assert info["crs"] == CRS and info["transform"][0] == 0.1 and info["licence"] == "private"
    assert info["semantic_hand_pct"] > 0  # the painted corner
    with Image.open(out / first["file_name"]) as rgb:
        assert rgb.size == (512, 512) and rgb.mode == "RGB"
    height = np.asarray(Image.open(out / info["height"]))
    assert height.dtype == np.uint16 and 1500 < height.max() < 65535
    semantic = np.asarray(Image.open(out / info["semantic"]))
    assert L.BY_NAME["tree"] in semantic and L.BY_NAME["road"] in semantic
    added = [a for a in data["annotations"] if a["divi"]["source"] == "hand"]
    assert added[0]["divi"]["outline"] == "estimated" and added[0]["num_keypoints"] == 1
    assert added[0]["divi"]["height_m"] == 6.0 and added[0]["divi"]["crown_diameter_m"] == 4.0
    assert 11 < added[0]["area"] * L.GSD_M**2 < 13  # a circle of 4 m across, not 3
    rules = [a["divi"] for a in data["annotations"] if a["divi"]["source"] == "rule"]
    assert all(r["height_m"] > 0 and r["crown_diameter_m"] > 0 for r in rules if "height_m" in r)
    assert all(len(a["keypoints"]) == 3 for a in data["annotations"] if a["category_id"] == 1)
    readme = (out / "README.txt").read_text("utf-8")
    assert "Tiles: 4 train, 0 val, 0 test" in readme and "Tree outlines:" in readme
    assert "no test tiles" in readme
    # again, with the areas checked by hand and a licence that lets BrODi learn from them
    ref = area_file(tmp_path, (0, 110), (0, 110), "geojson")  # a block of 55 m
    again = export_labels(analysed, out, site="s", licence="brodi", reference=ref)
    # one whole test tile in the middle of the block; the grid's tiles touching it are left
    # out of training (they would hold checked trees), here all four
    assert again.tiles == {"train": 0, "val": 0, "test": 1} and again.problems == []
    test = json.loads((out / "test.json").read_text("utf-8"))
    image = test["images"][0]
    assert image["file_name"] == "images/s_b01_t01.jpg"
    assert image["divi"]["transform"][2] == pytest.approx(GRID.c + 1.9, abs=0.05)
    assert image["divi"]["block"] == 1 and "row" not in image["divi"]
    assert image["divi"]["checked"] == list(L.FROM_RULES)
    assert {a["divi"]["source"] for a in test["annotations"]} == {"hand"}
    assert not list((out / "images").glob("my_site*"))  # the earlier tiles are gone


def test_a_picture_with_holes_and_what_cannot_be_done(analysed: Path, tmp_path: Path) -> None:
    ortho = analysed / "odm_orthophoto" / "odm_orthophoto.tif"
    with rasterio.open(ortho) as src:
        rgb, profile = src.read(), src.profile
    alpha = np.full(rgb.shape[1:], 255, dtype=np.uint8)
    alpha[:, 110:] = 0  # no picture east of 55 m
    with rasterio.open(tmp_path / "o.tif", "w", **(profile | {"count": 4})) as dst:
        dst.write(np.concatenate([rgb, alpha[None]]))
    copy = tmp_path / "maps" / "results"
    for rel in ("canopy/chm.tif", "analysis/landcover.tif"):
        (copy / rel).parent.mkdir(parents=True, exist_ok=True)
        (copy / rel).write_bytes((analysed / rel).read_bytes())
    with pytest.raises(LabelsError, match="no orthophoto"):
        export_labels(copy, tmp_path / "l", site="s")
    (copy / "odm_orthophoto").mkdir()
    (tmp_path / "o.tif").replace(copy / "odm_orthophoto" / "odm_orthophoto.tif")
    done = export_labels(copy, tmp_path / "l", site="s")  # no trees, no buildings
    assert sum(done.tiles.values()) == 2 and done.things == {"tree": {}, "building": {}}
    assert results_of(tmp_path / "maps") == copy and results_of(copy) == copy
    with pytest.raises(LabelsError, match="unknown licence"):
        export_labels(copy, tmp_path / "l", site="s", licence="mine")
    (tmp_path / "busy").mkdir()
    (tmp_path / "busy" / "thesis.docx").write_bytes(b"x")
    with pytest.raises(LabelsError, match="holds other files"):
        export_labels(copy, tmp_path / "busy", site="s")
    (copy / "canopy" / "chm.tif").unlink()
    with pytest.raises(LabelsError, match="run the analyses first"):
        export_labels(copy, tmp_path / "l", site="s")


def test_the_commands(analysed: Path, tmp_path: Path) -> None:
    out = tmp_path / "lab"
    done = runner.invoke(
        app, ["labels", "export", str(analysed), "--out", str(out), "--licence", "brodi"]
    )
    assert done.exit_code == 0, done.output
    assert "tiles: 4 train" in done.output and "warning: no test tiles" in done.output
    checked = runner.invoke(app, ["labels", "check", str(out)])
    assert checked.exit_code == 0 and "Labels: usable" in checked.output
    data = json.loads((out / "train.json").read_text("utf-8"))
    data["images"][0]["divi"]["licence"] = "mine"
    (out / "train.json").write_text(json.dumps(data), "utf-8")
    bad = runner.invoke(app, ["labels", "check", str(out)])
    assert bad.exit_code == 1 and "unknown licence" in bad.output
    (out / "val.json").write_text("{", "utf-8")
    assert "could not be read" in runner.invoke(app, ["labels", "check", str(out)]).output
    assert runner.invoke(app, ["labels", "check", str(tmp_path)]).exit_code == 1
    failed = runner.invoke(app, ["labels", "export", str(tmp_path)])
    assert failed.exit_code == 1 and "no orthophoto" in failed.output


def test_a_checked_area_smaller_than_a_tile_gives_no_test_tile(
    analysed: Path, tmp_path: Path
) -> None:
    ref = area_file(tmp_path, (0, 60), (0, 60), "kml")  # 30 m: a tile is 51.2 m
    done = export_labels(analysed, tmp_path / "labels", site="s", reference=ref)
    assert done.tiles["test"] == 0 and done.tiles["train"] == 3  # the touched tile left out
    said = [p.text for p in done.problems]
    assert any("checked area 1 is smaller than a tile" in t for t in said)
