# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The blocks a person checks in full are kept with the maps: shown on the editor maps, used
by the export of training data and by the score."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from avispria.adapters.area_file import AreaFileError
from avispria.app.checked_areas import CHECKED, checked_file, forget_checked, keep_checked
from avispria.app.cli import app
from avispria.app.labels_export import export_labels
from avispria.app.labels_score import score_rules
from avispria.app.surface_workflow import run_analysis
from forestscene import area_file, scene

runner = CliRunner()


@pytest.fixture(scope="module")
def analysed(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root, _ = scene(tmp_path_factory.mktemp("forest"))
    run_analysis(root, "forest")
    return root


@pytest.fixture
def maps(analysed: Path, tmp_path: Path) -> Path:
    return Path(shutil.copytree(analysed, tmp_path / "maps"))


def two_blocks(tmp_path: Path) -> Path:
    """Two touching blocks in one KML: they stay two blocks (not joined into one area)."""
    texts = []
    for cols in ((0, 105), (105, 215)):  # 52.5 m and 55 m (the second a little off the map)
        one = area_file(tmp_path, (0, 110), cols, "kml").read_text("utf-8")
        texts.append(one.split("<Placemark>")[1].split("</Placemark>")[0])
    path = tmp_path / "blocks.kml"
    placemarks = "".join(f"<Placemark>{t}</Placemark>" for t in texts)
    path.write_text(f'<kml xmlns="http://www.opengis.net/kml/2.2">{placemarks}</kml>', "utf-8")
    return path


def test_the_blocks_are_kept_with_the_maps_one_by_one(maps: Path, tmp_path: Path) -> None:
    assert checked_file(maps) is None
    assert keep_checked(maps, two_blocks(tmp_path)) == 2
    kept = checked_file(maps)
    assert kept == maps / CHECKED
    features = json.loads(kept.read_text("utf-8"))["features"]
    assert [f["properties"]["block"] for f in features] == [1, 2]
    assert all(f["geometry"]["type"] == "Polygon" for f in features)
    forget_checked(maps)
    assert checked_file(maps) is None
    forget_checked(maps)  # nothing to forget: no error


def test_a_file_without_areas_is_refused_and_nothing_is_kept(maps: Path, tmp_path: Path) -> None:
    empty = tmp_path / "empty.geojson"
    empty.write_text('{"type": "FeatureCollection", "features": []}', "utf-8")
    with pytest.raises(AreaFileError):
        keep_checked(maps, empty)
    assert checked_file(maps) is None


def test_export_and_score_use_the_kept_blocks(maps: Path, tmp_path: Path) -> None:
    keep_checked(maps, two_blocks(tmp_path))
    done = export_labels(maps, tmp_path / "labels", site="s")
    assert done.tiles["test"] == 2  # a whole tile in each block
    test = json.loads((tmp_path / "labels" / "test.json").read_text("utf-8"))
    assert sorted(i["divi"]["block"] for i in test["images"]) == [1, 2]
    scored = score_rules(maps, tmp_path / "scores")
    assert scored.scores["trees"]["fn"] == 0


def test_the_score_without_blocks_says_where_to_give_them(maps: Path, tmp_path: Path) -> None:
    from avispria.app.labels_score import ScoreError

    with pytest.raises(ScoreError, match="no checked areas"):
        score_rules(maps, tmp_path / "scores")


def test_the_command_keeps_and_forgets_the_blocks(maps: Path, tmp_path: Path) -> None:
    said = runner.invoke(app, ["labels", "areas", str(maps), str(two_blocks(tmp_path))])
    assert said.exit_code == 0, said.output
    assert "2 checked areas kept" in said.output
    assert checked_file(maps) is not None
    said = runner.invoke(app, ["labels", "score", str(maps)])  # no --reference: the kept ones
    assert said.exit_code == 0, said.output
    said = runner.invoke(app, ["labels", "areas", str(maps), "--forget"])
    assert said.exit_code == 0 and checked_file(maps) is None
