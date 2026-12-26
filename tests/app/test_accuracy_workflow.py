# SPDX-FileCopyrightText: 2026 Divi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Checkpoints measured on the ground against the maps."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from avispria.app.accuracy_workflow import TABLE, AccuracyError, read_points, save_accuracy
from avispria.app.cli import app
from avispria.app.surface_workflow import run_analysis
from checkpointscene import checkpoints
from forestscene import scene

runner = CliRunner()


def test_the_maps_are_checked_against_points_measured_on_the_ground(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    run_analysis(root, "forest")
    found = save_accuracy(root, checkpoints(root, tmp_path))
    v, h = found["vertical"], found["horizontal"]
    assert v["n"] == 6 and v["mean_m"] == pytest.approx(0.2, abs=0.01)
    assert h["n"] == 6 and h["rmse_x_m"] == pytest.approx(0.03, abs=0.005)
    assert any("fewer than 20" in n for n in found["notes"])
    assert any("outside the maps" in n for n in found["notes"])
    with (root / TABLE).open(encoding="utf-8") as f:
        table = list(csv.DictReader(f))
    assert len(table) == 7 and table[-1]["dz_m"] == ""
    summary = json.loads((root / "analysis" / "surface_summary.json").read_text("utf-8"))
    assert summary["accuracy"]["vertical"]["n"] == 6


def test_a_points_file_is_read_with_the_usual_column_names(tmp_path: Path) -> None:
    path = tmp_path / "p.csv"
    path.write_text("ID,Lat,Lon,Elevation\nA,51.47,-0.001,12.5\n", encoding="utf-8")
    (point,) = read_points(path)
    assert point.name == "A" and point.height == 12.5 and point.map_lat is None
    path.write_text("name,lat,lon\nA,51.47,-0.001\n", encoding="utf-8")
    with pytest.raises(AccuracyError, match="height"):
        read_points(path)
    path.write_text("name,lat,lon,z\nA,north,-0.001,3\n", encoding="utf-8")
    with pytest.raises(AccuracyError, match="line 2"):
        read_points(path)


def test_the_command_line_checks_the_maps(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    run_analysis(root, "forest")
    found = runner.invoke(app, ["accuracy", str(root), str(checkpoints(root, tmp_path))])
    assert found.exit_code == 0, found.output
    assert "RMSE" in found.output and "higher than the points" in found.output
