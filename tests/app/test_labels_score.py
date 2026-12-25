# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Dīvi's automatic analysis scored in the areas a person checked by hand."""

from __future__ import annotations

import csv
import json
import os
import shutil
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import shapely
from pyproj import Transformer
from shapely.geometry import mapping, shape
from typer.testing import CliRunner

from avispria.app.cli import app
from avispria.app.edits import TREES, EditFile, tree_step
from avispria.app.labels_score import SCORES_JSON, SCORES_MD, ScoreError, score_rules
from avispria.app.landcover_edits import LANDCOVER, paint_step
from avispria.app.surface_workflow import AUTOMATIC_FILE, AUTOMATIC_TOPS, run_analysis
from avispria.core import landcover as lc
from forestscene import CRS, area_file, scene

runner = CliRunner()
TO_LL = Transformer.from_crs(CRS, "EPSG:4326", always_xy=True)
TO_MAP = Transformer.from_crs("EPSG:4326", CRS, always_xy=True)
NORTH = 2_659_950.0  # the checked half: rows 0 to 100, six of the nine trees


@pytest.fixture(scope="module")
def analysed(tmp_path_factory: pytest.TempPathFactory) -> Path:
    tmp = tmp_path_factory.mktemp("forest")
    root, _ = scene(tmp)
    run_analysis(root, "forest")
    return root


@pytest.fixture
def maps(analysed: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(analysed, tmp_path / "maps"))


def checked(tmp_path: Path) -> Path:
    return area_file(tmp_path, (0, 100), (0, 200), "geojson")


def tops_inside(results: Path) -> list[tuple[float, float, float]]:
    """The automatic tops in the checked half, as map x, y and height."""
    with (results / "canopy" / "crowns.csv").open(newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["structure"] != "True"]
    found = [
        (*TO_MAP.transform(float(r["lon"]), float(r["lat"])), float(r["height_m"])) for r in rows
    ]
    return sorted(t for t in found if t[1] > NORTH)


def moved(feature: dict[str, Any], dx_m: float) -> dict[str, Any]:
    def move(coords: np.ndarray) -> np.ndarray:
        xs, ys = TO_MAP.transform(coords[:, 0], coords[:, 1])
        return np.column_stack(TO_LL.transform(np.asarray(xs) + dx_m, ys))

    return feature | {"geometry": mapping(shapely.transform(shape(feature["geometry"]), move))}


def test_maps_nobody_corrected_score_perfectly_and_say_why(analysed: Path, tmp_path: Path) -> None:
    done = score_rules(analysed, tmp_path / "out", reference=checked(tmp_path))
    trees = done.scores["trees"]
    assert (trees["tp"], trees["fp"], trees["fn"], trees["f1"]) == (6, 0, 0, 1.0)
    assert trees["heights"] is None and done.scores["crowns"] is None
    assert done.scores["areas"]["overall"] == 1.0
    assert done.scores["reference_ha"] == 0.5
    said = " ".join(p.text for p in done.problems)
    assert "no tree was corrected" in said and "no area was painted" in said
    assert json.loads((tmp_path / "out" / SCORES_JSON).read_text("utf-8")) == done.scores
    table = (tmp_path / "out" / SCORES_MD).read_text("utf-8")
    assert "| Tree tops (within 1.5 m) | 6 | 0 | 0 | 1.000 | 1.000 | 1.000 |" in table
    assert "no tree was corrected" in table
    assert not (analysed / "canopy" / AUTOMATIC_TOPS).exists()  # nothing corrected: crowns.csv


def test_a_tree_top_a_building_correction_removed_still_counts_against_the_rules(
    maps: Path, tmp_path: Path
) -> None:
    x, y, _ = tops_inside(maps)[0]
    roof = [(x - 7, y - 7), (x + 7, y - 7), (x + 7, y + 7), (x - 7, y + 7)]  # the whole crown
    EditFile(maps, LANDCOVER).add(paint_step(lc.BUILDING, [TO_LL.transform(*p) for p in roof]))
    run_analysis(maps, "forest")
    assert len(tops_inside(maps)) == 5  # the corrected analysis: no top on the roof
    with (maps / "canopy" / AUTOMATIC_TOPS).open(newline="", encoding="utf-8") as f:
        kept = list(csv.DictReader(f))
    assert {"lon", "lat", "height_m", "structure"} <= set(kept[0])
    done = score_rules(maps, tmp_path / "out", reference=checked(tmp_path))
    trees = done.scores["trees"]
    assert (trees["tp"], trees["fp"], trees["fn"]) == (5, 1, 0)  # the roof top was the rules'


def test_what_a_person_corrected_is_what_the_rules_got_wrong(maps: Path, tmp_path: Path) -> None:
    tops = tops_inside(maps)
    edits = EditFile(maps, TREES)
    edits.add(tree_step("remove", *TO_LL.transform(*tops[0][:2])))  # not a tree: wrong
    edits.add(tree_step("add", *TO_LL.transform(500_095.0, 2_659_995.0)))  # missed
    x, y, _ = tops[1]  # 3 m off: wrong where it is, missed where it should be
    edits.add(tree_step("move", *TO_LL.transform(x, y), to=TO_LL.transform(x + 3.0, y)))
    x, y, height = tops[2]  # measured in the field: 2 m taller than Dīvi's height model
    edits.add(tree_step("set", *TO_LL.transform(x, y), values={"height_m": height + 2.0}))
    square = [(500_080.0, 2_659_960.0), (500_090.0, 2_659_960.0), (500_090.0, 2_659_970.0),
              (500_080.0, 2_659_970.0)]  # fmt: skip
    EditFile(maps, LANDCOVER).add(paint_step(lc.WATER, [TO_LL.transform(*p) for p in square]))
    run_analysis(maps, "forest")
    assert (maps / "analysis" / AUTOMATIC_FILE).is_file()
    crowns = json.loads((maps / "canopy" / "crowns.geojson").read_text("utf-8"))["features"]
    drawn = [
        f
        for f in crowns
        if TO_MAP.transform(f["properties"]["lon"], f["properties"]["lat"])[1] > NORTH
    ]
    drawn = drawn[1:]  # one crown not drawn: the rules found a crown that is not there
    drawn[0] = moved(drawn[0], 5.0)  # one drawn 5 m away from the rules' crown
    hand = tmp_path / "crowns.geojson"
    hand.write_text(json.dumps({"type": "FeatureCollection", "features": drawn}), "utf-8")

    done = score_rules(maps, tmp_path / "out", reference=checked(tmp_path), crowns=hand)
    trees = done.scores["trees"]
    assert (trees["tp"], trees["fp"], trees["fn"]) == (4, 2, 2)
    assert trees["heights"] == {"n": 1, "mae_m": 2.0, "bias_m": -2.0}
    crowns_found = done.scores["crowns"]
    assert (crowns_found["tp"], crowns_found["fp"], crowns_found["fn"]) == (4, 2, 1)
    assert crowns_found["mean_iou"] == 1.0
    areas = done.scores["areas"]
    assert areas["classes"]["water"] == {
        "iou": 0.0, "users": None, "producers": 0.0, "truth_m2": 100.0, "found_m2": 0.0,
    }  # fmt: skip
    assert areas["overall"] == pytest.approx(0.98, abs=0.001)
    assert not done.problems


def test_what_cannot_be_scored(maps: Path, tmp_path: Path) -> None:
    with pytest.raises(ScoreError, match="do not lie on these maps"):
        score_rules(
            maps, tmp_path / "out", reference=area_file(tmp_path, (900, 950), (0, 50), "kml")
        )
    x, y, _ = tops_inside(maps)[0]
    EditFile(maps, TREES).add(tree_step("remove", *TO_LL.transform(x, y)))
    corners = [(500_080.0, 2_659_960.0), (500_090.0, 2_659_960.0), (500_090.0, 2_659_970.0)]
    EditFile(maps, LANDCOVER).add(paint_step(lc.WATER, [TO_LL.transform(*p) for p in corners]))
    done = score_rules(maps, tmp_path / "out", reference=checked(tmp_path))
    assert done.scores["trees"] is None and done.scores["areas"] is None
    said = " ".join(p.text for p in done.problems if p.level == "error")
    assert said.count("apply the corrections first") == 2
    run_analysis(maps, "forest")
    os.remove(maps / "analysis" / AUTOMATIC_FILE)  # as after an analysis by an earlier Dīvi
    (maps / "analysis" / "trees.geojson").unlink()
    done = score_rules(maps, tmp_path / "out", reference=checked(tmp_path))
    assert done.scores["trees"] is None and done.scores["areas"] is None
    said = " ".join(p.text for p in done.problems)
    assert "run the analysis again" in said and "tree inventory" in said
    (maps / "analysis" / "landcover.tif").unlink()
    with pytest.raises(ScoreError, match="run the analyses first"):
        score_rules(maps, tmp_path / "out", reference=checked(tmp_path))


def test_the_command(analysed: Path, tmp_path: Path) -> None:
    out = tmp_path / "scores"
    found = runner.invoke(
        app,
        [
            "labels",
            "score",
            str(analysed),
            "--reference",
            str(checked(tmp_path)),
            "--out",
            str(out),
        ],
    )
    assert found.exit_code == 0, found.output
    assert "| Tree tops (within 1.5 m) | 6 | 0 | 0 |" in found.output
    assert "Crowns: not scored" in found.output and (out / SCORES_JSON).is_file()
    far = area_file(tmp_path, (900, 950), (0, 50), "kml")
    found = runner.invoke(app, ["labels", "score", str(analysed), "--reference", str(far)])
    assert found.exit_code == 1 and "do not lie on these maps" in found.output
