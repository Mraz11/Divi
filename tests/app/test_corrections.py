# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The corrections together: in words, on record, in the report, the map images and the export,
and copied to an earlier flight's maps."""

import csv
import json
from pathlib import Path

import pytest
from pyproj import CRS
from typer.testing import CliRunner

from avispria.app import corrections, edits
from avispria.app import landcover_edits as le
from avispria.app import map_edits as me
from avispria.app.cli import app
from avispria.app.edits import EditError, EditFile
from avispria.app.engines import Links
from avispria.app.export_corrections import layers as export_layers
from avispria.app.export_workflow import run_export
from avispria.app.figure import draw
from avispria.app.report_data import gather
from avispria.app.report_html import render
from avispria.app.surface_workflow import run_analysis
from avispria.core.figure_spec import FigureSpec
from avispria.core.landcover import TREE
from forestscene import scene


def _first(root: Path) -> tuple[float, float]:
    rows = list(csv.DictReader((root / "analysis" / "trees.csv").read_text().splitlines()))
    return float(rows[0]["lon"]), float(rows[0]["lat"])


def _correct(root: Path) -> tuple[float, float]:
    lon, lat = _first(root)
    ring = [(lon, lat), (lon + 5e-5, lat), (lon + 5e-5, lat + 5e-5)]
    EditFile(root, edits.TREES).change(
        [edits.tree_step("set", lon, lat, values={"dbh_cm": 30}), edits.tree_step("remove", 0, 0)]
    )
    EditFile(root, edits.GROUND).change([edits.ground_point(lon + 2e-4, lat + 2e-4)])
    EditFile(root, le.LANDCOVER).change(
        [le.paint_step(TREE, ring), le.thresholds_step({"raised_m": 2.5})]
    )
    EditFile(root, me.BUILDINGS).change([me.area("draw", ring), me.point("remove", 0, 0)])
    EditFile(root, me.ROADS).change([me.road([(lon, lat), (lon + 3e-4, lat)], 5.0)])
    EditFile(root, me.RULE).change([me.settings_step({"reach_m": 150})])
    EditFile(root, me.SYMPTOMS).change([me.verdict(lon, lat, "healthy")])
    return lon, lat


@pytest.fixture(scope="module")
def corrected(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root, _ = scene(tmp_path_factory.mktemp("corr"))
    run_analysis(root, "urban")
    _correct(root)
    (root.parent / "divi_provenance.json").write_text(json.dumps({"engine": {}}), "utf-8")
    run_analysis(root, "urban")
    return root


def test_every_kind_is_named_and_recorded(corrected: Path) -> None:
    record = json.loads((corrected / corrections.RECORD).read_text("utf-8"))
    assert set(record["files"]) == set(corrections.NAMES)
    assert all(len(f["sha256"]) == 64 for f in record["files"].values())
    text = "\n".join(record["lines"])
    for start in (
        "Trees:",
        "Ground:",
        "Land cover:",
        "Buildings:",
        "Roads:",
        "3-30-300:",
        "Symptoms:",
    ):
        assert start in text
    assert "1 correction(s) found no tree" in text and "trees and buildings from 2.5 m" in text
    assert "150 m" in text and "1 healthy" in text
    prov = json.loads((corrected.parent / "divi_provenance.json").read_text("utf-8"))
    assert prov["corrections"]["lines"] == record["lines"]


def test_report_map_images_and_export_say_so(corrected: Path) -> None:
    html = render(gather(Links(maps_folder=str(corrected.parent)), "Corrected"))
    assert "Corrected by hand" in html and "Buildings:" in html
    caption = draw(FigureSpec("landcover", caption="Site"), corrected)._suptitle
    assert caption is None  # no title asked for
    fig = draw(FigureSpec("landcover", caption="Site"), corrected)
    assert "corrections made by hand" in fig._supxlabel.get_text()
    plain = draw(FigureSpec("orthophoto"), corrected)
    assert plain._supxlabel is None
    found = {
        layer.name: len(layer.geometries) for layer in export_layers(corrected, CRS("EPSG:32646"))
    }
    assert found["corrections_points"] >= 5 and found["corrections_areas"] == 2
    assert found["corrections_lines"] == 1
    outcome = run_export(corrected.parent)
    readme = (outcome.folder / "README.txt").read_text("utf-8")
    assert "Corrected by hand before this export" in readme


def test_corrections_copy_to_another_flight(corrected: Path, tmp_path: Path) -> None:
    other, _ = scene(tmp_path)
    copied = corrections.copy(corrected, other)
    assert copied["trees"] == 2 and copied["rule"] == 1
    assert EditFile(other, me.ROADS).can_undo
    with pytest.raises(EditError, match="same maps"):
        corrections.copy(other, other)
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(EditError, match="no corrections"):
        corrections.copy(empty, other)
    result = CliRunner().invoke(app, ["copy-corrections", str(corrected), str(other)])
    assert result.exit_code == 0 and "trees" in result.output
    bad = CliRunner().invoke(app, ["copy-corrections", str(empty), str(other)])
    assert bad.exit_code == 1 and "Nothing copied" in bad.output
    shown = CliRunner().invoke(app, ["analyse", str(other), "--profile", "urban"])
    assert "Corrected by hand:" in shown.output


def test_without_corrections_the_record_goes(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    run_analysis(root, "forest")
    assert not (root / corrections.RECORD).exists()
    EditFile(root, me.ROADS).change([me.point("remove", 0, 0)])
    (root.parent / "divi_provenance.json").write_text("{}", "utf-8")
    run_analysis(root, "forest")
    assert (root / corrections.RECORD).is_file()
    EditFile(root, me.ROADS).reset()
    (root.parent / "divi_provenance.json").write_text(
        json.dumps({"engine": {}, "corrections": {"lines": []}}), "utf-8"
    )
    run_analysis(root, "forest")
    assert not (root / corrections.RECORD).exists()
    prov = json.loads((root.parent / "divi_provenance.json").read_text("utf-8"))
    assert "corrections" not in prov
    assert corrections.describe(None, None, None) == []
