# SPDX-FileCopyrightText: 2026 Dīvi contributors
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A town: the whole map read as one, and zones drawn by hand, each with its numbers."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from typer.testing import CliRunner

from avispria.app.analysis_status import overview
from avispria.app.cli import app
from avispria.app.surface_workflow import run_analysis
from avispria.app.zones_workflow import drawn, keep_drawn
from forestscene import area_file, scene

runner = CliRunner()


def summary_of(root: Path) -> dict:
    return json.loads((root / "analysis" / "surface_summary.json").read_text("utf-8"))


def test_a_town_is_read_whole_and_zone_by_zone(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    run_analysis(root, "urban")
    zones = summary_of(root)["zones"]
    assert zones["zones"] == 0 and "no zones drawn yet" in zones["note"]
    town = zones["town"]
    assert town["area_m2"] > 0 and {"canopy_pct", "sealed_pct", "meets_30"} <= set(town)
    card = {c.analysis.key: c for c in overview(root.parent).cards}["zones"]
    assert card.analysis.group == "Town" and card.number.endswith("% tree canopy")
    assert keep_drawn(root, area_file(tmp_path, (0, 100), (0, 200), "kml")) == 1
    assert len(drawn(root)) == 1
    run_analysis(root, "urban")
    zones = summary_of(root)["zones"]
    assert zones["zones"] == 1 and zones["meeting_30"] in (0, 1)
    with (root / "analysis" / "zones.csv").open(newline="", encoding="utf-8") as f:
        (row,) = list(csv.DictReader(f))
    assert float(row["area_m2"]) == 5000.0 and "canopy_pct" in row  # 50 m x 100 m
    feature = json.loads((root / "analysis" / "zones.geojson").read_text("utf-8"))["features"][0]
    assert feature["properties"]["id"] == 1


def test_only_a_town_has_zones(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    run_analysis(root, "forest")
    assert "zones" not in summary_of(root)
    assert "zones" not in {c.analysis.key for c in overview(root.parent).cards}


def test_the_zones_command(tmp_path: Path) -> None:
    root, _ = scene(tmp_path)
    run_analysis(root, "urban")
    block = area_file(tmp_path, (0, 100), (0, 200), "kml")
    said = runner.invoke(app, ["zones", str(root), "--drawn", str(block)])
    assert said.exit_code == 0, said.output
    assert "1 zone" in said.output and "tree canopy" in said.output
    said = runner.invoke(app, ["zones", str(root), "--forget"])
    assert said.exit_code == 0 and drawn(root) == []
